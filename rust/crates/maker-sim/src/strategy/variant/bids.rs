//! The bids of the styles that take their price from the book or from the model.

use updown_core::{Action, Side};

use super::{model, Anchor, Rules, SizeRule, Skew, Style};
use crate::strategy::common::cap_pair;
use crate::strategy::zones::{zone, Zone, ZONES};
use crate::strategy::{weighted_middle, Quote, Signals, View};

pub fn quotes(rules: &Rules, zones: &[Zone; ZONES], view: &View, signals: &Signals) -> Vec<Quote> {
    let mut quotes = Vec::new();
    for side in Side::BOTH {
        let Some((top, shares)) = first_bid(rules, view, signals, side) else {
            continue;
        };
        for level in 0..rules.levels.max(1) {
            let cents = top - i64::from(level) * rules.level_gap.max(1);
            if cents < 1 {
                break;
            }
            if allowed(rules, zones, view.seconds_left, cents) {
                quotes.push(Quote {
                    side,
                    action: Action::Buy,
                    cents,
                    shares,
                });
            }
        }
    }
    quotes
}

/// Whether the price zones and what was learned let a bid be placed at this price.
fn allowed(rules: &Rules, zones: &[Zone; ZONES], seconds_left: i64, cents: i64) -> bool {
    if cents < rules.price_floor || cents > rules.price_ceiling {
        return false;
    }
    let too_high = |most| seconds_left <= rules.late_seconds && cents > most;
    if rules.late_price_ceiling.is_some_and(too_high) {
        return false;
    }
    let Some(learning) = rules.learning else {
        return true;
    };
    let zone = zones[zone(seconds_left, cents)];
    if zone.results < learning.results {
        return !learning.reversed;
    }
    let paid = zone.value >= learning.least_cents as f64 / 100.0;
    paid != learning.reversed
}

/// Price and size of the highest bid on a side, or `None` to stay out.
fn first_bid(rules: &Rules, view: &View, signals: &Signals, side: Side) -> Option<(i64, f64)> {
    let (best_bid, best_ask) = view.top(side)?;
    if best_ask - best_bid < rules.min_spread || best_ask <= 1 {
        return None;
    }
    let too_long = |most| view.book(side).bid_size(best_bid) > most;
    let too_busy = |most| signals.buys_last_minute >= most;
    if rules.queue_max.is_some_and(too_long) || rules.most_buys_per_minute.is_some_and(too_busy) {
        return None;
    }

    let moved = signals.binance_bps;
    if rules.calm_bps > 0.0 && moved.abs() >= rules.calm_bps {
        return None;
    }
    let mut lead_step = 0;
    if rules.lead_bps > 0.0 && moved.abs() >= rules.lead_bps {
        let favored_up = (moved > 0.0) != rules.lead_reversed;
        if favored_up != (side == Side::Up) {
            return None;
        }
        lead_step = rules.lead_step_up;
    }

    let middle = (best_bid + best_ask) / 2;
    let late_model = model::late_cents(rules, view, signals, side);
    let excess = view.excess(side);
    if rules.style == Style::TwoSided {
        if rules.max_excess.is_some_and(|most| excess > most) {
            return None;
        }
    } else {
        let by_model = late_model.filter(|_| rules.favorite_by_model);
        let favorite = by_model.unwrap_or(middle) >= rules.favorite_cents;
        if favorite != (rules.style == Style::Favorite) {
            return None;
        }
    }

    let fair = late_model.unwrap_or(middle);
    if rules.model_gap_cents > 0 && (fair - middle).abs() < rules.model_gap_cents {
        return None;
    }
    let favorite_only = |from| view.seconds_left <= from && fair < rules.favorite_cents;
    if rules.favorite_from_seconds.is_some_and(favorite_only) {
        return None;
    }
    let age = signals.bid_age_ms[side.index()];
    if rules.price_age_ms > 0 && age < rules.price_age_ms {
        return None;
    }

    let excess = excess.max(0.0);
    let (mut skew_step, mut shares) = (0, rules.order_shares);
    match rules.skew {
        Skew::None => {}
        Skew::LowerPrice {
            per_shares,
            most_cents,
        } => skew_step = ((excess / per_shares).floor() as i64).min(most_cents),
        Skew::SmallerOrder { gone_at_shares } => {
            let factor = (1.0 - excess / gone_at_shares).clamp(0.0, 1.0);
            shares = (shares * factor).floor();
        }
    }
    let loses = late_model.is_some_and(|cents| cents < 50);
    if loses && rules.losing_side_half_size {
        shares = (shares / 2.0).floor();
    }
    if shares < 1.0 {
        return None;
    }
    let lost_step = if loses {
        rules.losing_side_step_back
    } else {
        0
    };

    let held = view.held(side);
    let orders_held = (held / rules.order_shares).floor();
    match rules.size_rule {
        SizeRule::Same => {}
        SizeRule::Growing => {
            shares = (shares * (1.0 + 0.5 * orders_held).min(3.0))
                .floor()
                .max(1.0);
        }
        SizeRule::Shrinking => shares = (shares / (1.0 + orders_held)).floor().max(1.0),
    }
    let step = orders_held as i64;

    let base = match rules.anchor {
        Anchor::BestBid => best_bid,
        Anchor::WeightedMiddle => weighted_middle(view.book(side)).unwrap_or(middle) - 1,
        Anchor::OracleSteps => oracle_steps(rules, signals, side).unwrap_or(middle) - 1,
        Anchor::Model => fair - 1,
    };
    let toxic_step = (rules.toxicity_weight * signals.toxicity).round() as i64;
    let held_step = if rules.step_down_per_order { -step } else { 0 }
        + if rules.step_up_per_order { step } else { 0 };
    let late_step = if view.seconds_left <= rules.late_seconds {
        rules.late_offset_cents
    } else {
        0
    };
    let lags = held + rules.order_shares <= view.held(side.other());
    let lag_step = if lags { rules.lagging_step_up } else { 0 };

    let ceiling = (best_ask - 1).clamp(1, 99);
    let mut cents = (base - toxic_step + rules.offset_cents - skew_step - lost_step
        + late_step
        + lag_step
        + held_step
        + lead_step)
        .clamp(1, ceiling);
    let average = view.average_cents(side);
    if held > 0.0 && average > 0 {
        if let Some(most) = rules.most_above_average {
            cents = cents.min(average + most).max(1);
        }
        if rules
            .most_below_average
            .is_some_and(|most| cents < average - most)
        {
            return None;
        }
    }
    Some((cap_pair(view, side, cents, rules.pair_cap)?, shares))
}

/// A price that starts at 50 and moves a cent each time the oracle moves a step.
fn oracle_steps(rules: &Rules, signals: &Signals, side: Side) -> Option<i64> {
    let ahead = signals.spot_ahead.filter(|_| rules.binance_spot);
    let moved = ahead.or(signals.spot)? - signals.strike?;
    let up = (50.0 + moved / rules.oracle_step.max(0.01))
        .clamp(3.0, 97.0)
        .round() as i64;
    Some(match side {
        Side::Up => up,
        Side::Down => 100 - up,
    })
}

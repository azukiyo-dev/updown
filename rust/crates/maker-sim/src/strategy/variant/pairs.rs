//! The asks of a pair seller, on both sides of the pairs it split.

use updown_core::{Action, Side};

use super::{model, BelowFloor, PairFloor, Reference, Rules, SellAs, SellSides};
use crate::strategy::{Quote, Signals, View};

/// A side whose middle price is under this is dumped by the variants that dump late.
const LATE_DUMP_UNDER_CENTS: i64 = 40;

pub fn quotes(rules: &Rules, view: &View, signals: &Signals) -> Vec<Quote> {
    let tradable = Side::BOTH
        .into_iter()
        .all(|side| view.top(side).is_some_and(|(bid, ask)| ask > 1 && bid < 99));
    if !tradable {
        return Vec::new();
    }
    Side::BOTH
        .into_iter()
        .filter_map(|side| Some((side, ask_cents(rules, view, signals, side)?)))
        .flat_map(|(side, cents)| orders(rules, view.held(side), side, cents))
        .collect()
}

/// The model price of a side, for the rules that need one.
pub(super) fn fair(rules: &Rules, view: &View, signals: &Signals, side: Side) -> Option<i64> {
    if rules.model_before_last_minute {
        model::cents(rules, view, signals, side)
    } else {
        model::late_cents(rules, view, signals, side)
    }
}

/// Whether the model says a side is lost enough to be dumped.
pub(super) fn condemned(rules: &Rules, fair: i64) -> bool {
    if rules.dump_under_cents <= 0 {
        false
    } else if rules.dump_reversed {
        fair > 100 - rules.dump_under_cents
    } else {
        fair < rules.dump_under_cents
    }
}

/// Price of the lowest ask on a side, or `None` to sell nothing there.
fn ask_cents(rules: &Rules, view: &View, signals: &Signals, side: Side) -> Option<i64> {
    let held = view.held(side);
    let (bid, ask) = view.top(side)?;
    let (_, other_ask) = view.top(side.other())?;
    if held < 1.0 || (rules.ask_min_spread > 0 && ask - bid < rules.ask_min_spread) {
        return None;
    }
    if let Some(pace) = rules.shares_per_minute {
        let elapsed = (view.market_seconds - view.seconds_left).max(0) as f64;
        if signals.sold_shares[side.index()] >= pace * elapsed / 60.0 {
            return None;
        }
    }
    let fair = fair(rules, view, signals, side);
    if rules.sell_sides != SellSides::Both {
        let favorite = fair? >= 50;
        if favorite != (rules.sell_sides == SellSides::Favorite) {
            return None;
        }
    }
    // Our ask on one side is a bid on the other one.
    let age = signals.bid_age_ms[side.other().index()];
    if rules.price_age_ms > 0 && age < rules.price_age_ms {
        return None;
    }
    let sold_more = view.held(side.other()) - held;
    if rules.sold_excess_stop.is_some_and(|most| sold_more > most) {
        return None;
    }

    let mut cents = ask + rules.ask_offset_cents;
    if rules.ask_sum_over_dollar > 0 {
        cents = cents.max(100 + rules.ask_sum_over_dollar - other_ask);
    }
    if view.seconds_left <= rules.late_seconds {
        cents += rules.late_ask_offset;
    }
    if let Some(fair) = fair.filter(|_| rules.model_margin > 0) {
        cents = cents.max(fair + rules.model_margin);
    }

    let late_dump = rules
        .dump_last_seconds
        .is_some_and(|seconds| view.seconds_left < seconds)
        && (bid + ask) / 2 < LATE_DUMP_UNDER_CENTS;
    let dump = late_dump || fair.is_some_and(|fair| condemned(rules, fair));
    if dump {
        cents = bid + 1;
    } else if let Some(per) = rules.sold_excess_per_cent {
        cents += (sold_more.max(0.0) / per).floor() as i64;
    }
    if let Some(floor) = rules.pair_floor.filter(|_| !dump) {
        cents = kept_over_floor(floor, signals, side, other_ask, cents)?;
    }
    let cents = cents.clamp(bid + 1, 99);
    let waiting = |most| {
        view.book(side).ask_size(cents) + view.book(side.other()).bid_size(100 - cents) > most
    };
    (!rules.ask_queue_max.is_some_and(waiting)).then_some(cents)
}

/// The price once the pair floor had its say.
fn kept_over_floor(
    floor: PairFloor,
    signals: &Signals,
    side: Side,
    other_ask: i64,
    cents: i64,
) -> Option<i64> {
    let pair = (100 + floor.cents_over_dollar) as f64;
    let other = side.other().index();
    let least = if signals.sold_shares[other] > 0.0 {
        pair - signals.sold_dollars[other] / signals.sold_shares[other] * 100.0
    } else {
        match floor.reference {
            Reference::Half => 50.0 + floor.cents_over_dollar as f64 / 2.0,
            Reference::OtherAsk => pair - other_ask as f64,
            Reference::Free => 0.0,
        }
    };
    // Rounded first, so that a float a hair over a whole cent does not add one.
    let least = ((least * 1e6).round() / 1e6).ceil() as i64;
    match floor.below {
        BelowFloor::Skip => (cents >= least).then_some(cents),
        BelowFloor::Raise => Some(cents.max(least)),
        BelowFloor::OnlySell => (cents < least).then_some(cents),
    }
}

fn orders(rules: &Rules, held: f64, side: Side, cents: i64) -> Vec<Quote> {
    let ask = |cents, shares| Quote {
        side,
        action: Action::Sell,
        cents,
        shares,
    };
    match rules.sell_as {
        SellAs::OneOrder => vec![ask(cents, rules.order_shares.min(held.floor()))],
        SellAs::All => vec![ask(cents, held.floor().max(1.0))],
        SellAs::Ladder => {
            let mut left = held.floor();
            let mut orders = Vec::new();
            for cents in cents..=99 {
                if left < 1.0 {
                    break;
                }
                let shares = rules.order_shares.min(left);
                orders.push(ask(cents, shares));
                left -= shares;
            }
            orders
        }
    }
}

//! Bids around a price that leans away from the side already held.

use updown_core::{Action, Side};

use super::{Exposure, Rules};
use crate::strategy::common::cap_pair;
use crate::strategy::{Quote, Signals, View};

pub fn quotes(rules: &Rules, view: &View, signals: &Signals) -> Vec<Quote> {
    let (Some((bid_up, ask_up)), Some((_, ask_down))) = (view.top(Side::Up), view.top(Side::Down))
    else {
        return Vec::new();
    };
    if ask_up <= 1 || ask_down <= 1 {
        return Vec::new();
    }
    let middle = (bid_up + ask_up) as f64 / 2.0;
    let middle_cents = middle.round() as i64;

    let exposure = |side: Side, cents: i64| {
        let orders = view.excess(side).max(0.0) / rules.order_shares;
        match rules.exposure {
            Exposure::Shares => orders,
            Exposure::Uncertainty => {
                let chance = (cents as f64 / 100.0).clamp(0.0, 1.0);
                orders * chance * (1.0 - chance)
            }
        }
    };
    let (up, down) = (
        exposure(Side::Up, middle_cents),
        exposure(Side::Down, 100 - middle_cents),
    );

    let time = (view.seconds_left as f64 / view.market_seconds as f64).clamp(0.0, 1.0);
    let variance = view.price_noise.max(0.05).powi(2).max(1e-6);
    let (g, k) = (rules.risk_aversion, rules.fill_rate);
    let reserve = middle - (up - down) * g * variance * time;
    let half = 0.5 * g * variance * time
        + (1.0 / g) * (1.0 + g / k).ln()
        + rules.toxicity_weight * signals.toxicity;
    let (widen_up, widen_down) = if rules.wider_on_excess {
        (1.0 + up, 1.0 + down)
    } else {
        (1.0, 1.0)
    };
    let price_up = (reserve - half * widen_up).round() as i64;
    let price_down = (100.0 - (reserve + half * widen_down)).round() as i64;

    let bid = |(side, price, ask, mine, other): (Side, i64, i64, f64, f64)| {
        let (mut back, mut closer) = (0, 0);
        if let Some(lean) = rules.lean {
            if lean.silent_over_orders > 0.0 && mine > lean.silent_over_orders {
                return None;
            }
            back = (mine.floor() as i64).clamp(0, 10);
            closer = (lean.closer_cents * other).round() as i64;
        }
        if rules
            .max_excess
            .is_some_and(|most| view.excess(side) > most)
        {
            return None;
        }
        let cents = (price - back + closer).clamp(1, (ask - 1).clamp(1, 99));
        Some(Quote {
            side,
            action: Action::Buy,
            cents: cap_pair(view, side, cents, rules.pair_cap)?,
            shares: rules.order_shares,
        })
    };
    [
        (Side::Up, price_up, ask_up, up, down),
        (Side::Down, price_down, ask_down, down, up),
    ]
    .into_iter()
    .filter_map(bid)
    .collect()
}

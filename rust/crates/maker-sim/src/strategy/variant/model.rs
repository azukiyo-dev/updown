//! The price model as a variant reads it.

use updown_core::fair::{chance_up, FairInput};
use updown_core::Side;

use super::Rules;
use crate::strategy::{Signals, View};

/// Price of a side in cents. Before the last minute it only looks at the last price.
pub fn cents(rules: &Rules, view: &View, signals: &Signals, side: Side) -> Option<i64> {
    let ahead = signals
        .strike
        .zip(signals.spot_ahead)
        .filter(|_| rules.binance_spot);
    let chance = match ahead {
        Some((strike, spot)) => chance_up(&FairInput {
            strike,
            spot,
            window_mean: signals.window_mean,
            noise: signals.oracle_noise,
            seconds_left: view.seconds_left,
        }),
        None => view.chance_up,
    };
    let up = (chance? * 100.0).round() as i64;
    Some(match side {
        Side::Up => up,
        Side::Down => 100 - up,
    })
}

/// The same, only once the last minute has begun.
pub fn late_cents(rules: &Rules, view: &View, signals: &Signals, side: Side) -> Option<i64> {
    cents(rules, view, signals, side).filter(|_| view.window_started)
}

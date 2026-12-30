//! The price of each order, from the best bid and ask in cents.

use std::collections::VecDeque;

use crate::presets::{Preset, GAMMA, KAPPA, LIQUIDATE_S, LIQUIDATE_UNDER, SELL_MARGIN};

/// What is held on the side being quoted and on the other one.
#[derive(Clone, Copy, Debug, Default)]
pub struct Inventory {
    pub held: f64,
    pub other: f64,
    /// Average price paid for a share of the other side, 0 to 1.
    pub other_price: f64,
}

impl Inventory {
    /// Keeps the price of a pair under the limit: applies when this side is behind.
    fn pair_cap(&self, price: i64, pair_max: i64) -> Option<i64> {
        if pair_max >= 100 || self.other - self.held <= 0.001 || self.other_price <= 0.0 {
            return Some(price);
        }
        let cap = pair_max - (self.other_price * 100.0).round() as i64;
        (cap >= 1).then(|| price.min(cap))
    }

    fn too_far_ahead(&self, skew: f64) -> bool {
        skew > 0.0 && self.held - self.other > skew
    }
}

/// The bid of a strategy that follows the book. `fair` is the fair price of this side.
pub fn book_bid(
    preset: &Preset,
    (bid, ask): (i64, i64),
    inventory: Inventory,
    size: f64,
    fair: Option<i64>,
) -> Option<i64> {
    if inventory.too_far_ahead(preset.skew) || ask - bid < preset.min_spread || ask <= 1 {
        return None;
    }
    let step = if preset.refill_step {
        (inventory.held / size).floor() as i64
    } else {
        0
    };
    let base = if preset.oracle_anchor {
        fair.map_or((bid + ask) / 2 - 1, |fair| fair - 1)
    } else {
        bid
    };
    let price = (base + preset.offset - step).clamp(1, (ask - 1).clamp(1, 99));
    inventory.pair_cap(price, preset.pair_max)
}

/// The two bids of Avellaneda and Stoikov, Up then Down. `mid` is the middle of the Up
/// book, `ahead` the orders held on Up minus those held on Down.
pub fn avellaneda(mid: f64, ahead: f64, seconds_left: i64, volatility: f64) -> (i64, i64) {
    let time = (seconds_left as f64 / 300.0).clamp(0.0, 1.0);
    let variance = (volatility * volatility).max(1e-6);
    let reservation = mid - ahead * GAMMA * variance * time;
    let half = 0.5 * GAMMA * variance * time + (1.0 / GAMMA) * (1.0 + GAMMA / KAPPA).ln();
    (
        (reservation - half).round() as i64,
        (100.0 - (reservation + half)).round() as i64,
    )
}

/// The limits on an Avellaneda bid. It is not tied to the best bid.
pub fn bounded_bid(preset: &Preset, price: i64, ask: i64, inventory: Inventory) -> Option<i64> {
    if ask <= 1 || inventory.too_far_ahead(preset.skew) {
        return None;
    }
    let price = price.clamp(1, (ask - 1).clamp(1, 99));
    inventory
        .pair_cap(price, preset.pair_max)
        .filter(|p| *p >= 1)
}

/// The ask on shares bought at `paid` dollars each on average.
pub fn ask((bid, ask): (i64, i64), paid: f64, seconds_left: i64) -> Option<i64> {
    if ask <= 1 || bid >= 99 {
        return None;
    }
    let mid = bid + (ask - bid) / 2;
    if seconds_left < LIQUIDATE_S && mid < LIQUIDATE_UNDER {
        return Some((bid + 1).clamp(1, 99));
    }
    let wanted = (paid * 100.0).round() as i64 + SELL_MARGIN;
    Some(wanted.clamp(bid + 1, 99))
}

/// Volatility of the middle of the book in cents per square root of a second, from
/// `(time_ms, mid)` samples. 1 while there are too few of them.
pub fn volatility(samples: &VecDeque<(i64, f64)>) -> f64 {
    if samples.len() < 8 {
        return 1.0;
    }
    let (sum, count) = samples.iter().zip(samples.iter().skip(1)).fold(
        (0.0, 0.0),
        |(sum, count), ((t0, m0), (t1, m1))| {
            let seconds = ((t1 - t0) as f64 / 1000.0).max(0.05);
            let step = (m1 - m0) / f64::sqrt(seconds);
            (sum + step * step, count + 1.0)
        },
    );
    f64::sqrt(sum / count).clamp(0.05, 20.0)
}

/// The fair price of Up in cents, from the oracle. `mean` is the average of the part of
/// the last minute already seen, `noise` the typical move of the price in one second.
pub fn oracle_fair(seconds_left: i64, strike: f64, spot: f64, mean: f64, noise: f64) -> i64 {
    let seen = ((62 - seconds_left) as f64 / 60.0).clamp(0.0, 1.0);
    let expected = seen * mean + (1.0 - seen) * spot;
    let spread = (noise * ((seconds_left as f64 - 30.0).max(1.0)).sqrt() * (1.0 - seen)).max(0.5);
    let chance = 1.0 / (1.0 + (-1.702 * (expected - strike) / spread).exp());
    (100.0 * chance).clamp(2.0, 98.0).round() as i64
}

#[cfg(test)]
mod tests;

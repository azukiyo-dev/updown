//! A market cut into zones of time left and price, and what a share bought in each one was
//! worth.

use updown_core::Side;

use crate::sim::Bought;

/// Upper limits of the zones of seconds left and of price. The last zone has none.
const SECONDS: [i64; 4] = [30, 60, 120, 200];
const CENTS: [i64; 3] = [35, 65, 90];
pub const ZONES: usize = (SECONDS.len() + 1) * (CENTS.len() + 1);

#[derive(Clone, Copy, Default)]
pub struct Zone {
    /// What a share was worth at the end, less what it cost, in dollars.
    pub value: f64,
    pub results: u32,
}

pub fn zone(seconds_left: i64, cents: i64) -> usize {
    let time = SECONDS
        .iter()
        .filter(|&&limit| seconds_left >= limit)
        .count();
    let price = CENTS.iter().filter(|&&limit| cents >= limit).count();
    time * (CENTS.len() + 1) + price
}

/// Adds the result of a market to the zones its purchases were made in.
pub fn learn(zones: &mut [Zone; ZONES], bought: &[Bought], winner: Side) {
    for buy in bought {
        let paid = if buy.side == winner { 1.0 } else { 0.0 };
        let value = paid - buy.cents as f64 / 100.0;
        let zone = &mut zones[zone(buy.seconds_left, buy.cents)];
        // A plain mean for the first results, then recent ones weigh a tenth each.
        let weight = if zone.results < 10 {
            1.0 / f64::from(zone.results + 1)
        } else {
            0.1
        };
        zone.value += weight * (value - zone.value);
        zone.results += 1;
    }
}

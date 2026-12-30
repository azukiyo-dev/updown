//! Cuts a market into zones of time left and price, learns what a share bought in each
//! zone was worth, and stops bidding in the zones that lost.

use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;
use updown_core::Side;

use super::common::Bids;
use super::{About, Quote, Strategy, View};
use crate::sim::Bought;

/// Upper limits of the zones of seconds left and of price. The last zone has none.
const SECONDS: [i64; 4] = [30, 60, 120, 200];
const CENTS: [i64; 3] = [35, 65, 90];
const ZONES: usize = (SECONDS.len() + 1) * (CENTS.len() + 1);
/// A zone is tried until it has this many results.
const TRIALS: u32 = 5;

#[derive(Clone, Copy, Default)]
struct Zone {
    /// What a share was worth at the end, less what it cost, in dollars.
    value: f64,
    results: u32,
}

#[derive(Default)]
pub struct LearnedZones {
    zones: [Zone; ZONES],
}

fn zone(seconds_left: i64, cents: i64) -> usize {
    let time = SECONDS
        .iter()
        .filter(|&&limit| seconds_left >= limit)
        .count();
    let price = CENTS.iter().filter(|&&limit| cents >= limit).count();
    time * (CENTS.len() + 1) + price
}

impl Strategy for LearnedZones {
    fn about(&self) -> About {
        About {
            id: "learned-zones",
            name: "Learned zones",
            text: "Two-sided quotes that stop bidding at the times and prices where buying \
                   has lost money so far.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = Bids::default().settings();
        settings.push(("zones", json!(ZONES)));
        settings.push(("results before a zone is judged", json!(TRIALS)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        let mut quotes = Bids::default().at_best_bid(view);
        quotes.retain(|quote| {
            let zone = self.zones[zone(view.seconds_left, quote.cents)];
            zone.results < TRIALS || zone.value >= 0.0
        });
        quotes
    }

    fn learn(&mut self, bought: &[Bought], winner: Side) {
        for buy in bought {
            let paid = if buy.side == winner { 1.0 } else { 0.0 };
            let value = paid - buy.cents as f64 / 100.0;
            let zone = &mut self.zones[zone(buy.seconds_left, buy.cents)];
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
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_zone_can_be_reached() {
        let mut seen = [false; ZONES];
        for seconds in [0, 30, 60, 120, 200] {
            for cents in [1, 35, 65, 90] {
                seen[zone(seconds, cents)] = true;
            }
        }
        assert!(seen.iter().all(|&s| s));
    }

    #[test]
    fn the_value_of_a_zone_is_the_mean_of_its_results() {
        let mut strategy = LearnedZones::default();
        let buy = Bought {
            seconds_left: 100,
            side: Side::Up,
            cents: 40,
            shares: 5.0,
        };
        strategy.learn(&[buy], Side::Up);
        strategy.learn(&[buy], Side::Down);
        let zone = strategy.zones[zone(100, 40)];
        assert_eq!(zone.results, 2);
        assert!((zone.value - 0.1).abs() < 1e-9);
    }
}

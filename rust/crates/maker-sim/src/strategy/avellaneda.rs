//! The model of Avellaneda and Stoikov: a reservation price that leans away from the
//! inventory, and a spread that grows with the noise of the price.

use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;
use updown_core::{Action, Side};

use super::common::{cap_pair, ORDER_SHARES, PAIR_CAP_CENTS};
use super::{About, Quote, Strategy, View};

/// How strongly it avoids holding one side.
const GAMMA: f64 = 0.10;
/// How fast fills become rare away from the middle.
const KAPPA: f64 = 1.5;
const MAX_EXCESS: f64 = 10.0;

pub struct Avellaneda;

impl Strategy for Avellaneda {
    fn about(&self) -> About {
        About {
            id: "avellaneda",
            name: "Avellaneda-Stoikov",
            text: "Leans its two bids away from the side it already holds, and widens them \
                   when the price is restless.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        vec![
            ("order shares", json!(ORDER_SHARES)),
            ("gamma", json!(GAMMA)),
            ("kappa", json!(KAPPA)),
            ("most unpaired shares", json!(MAX_EXCESS)),
            ("most paid for a pair in cents", json!(PAIR_CAP_CENTS)),
        ]
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        let (Some((up_bid, up_ask)), Some((_, down_ask))) =
            (view.top(Side::Up), view.top(Side::Down))
        else {
            return Vec::new();
        };
        if up_ask <= 1 || down_ask <= 1 {
            return Vec::new();
        }
        let middle = (up_bid + up_ask) as f64 / 2.0;
        // Unpaired shares, counted in orders.
        let clips = |side| view.excess(side).max(0.0) / ORDER_SHARES;
        let lean = clips(Side::Up) - clips(Side::Down);
        let time = (view.seconds_left as f64 / view.market_seconds as f64).clamp(0.0, 1.0);
        let variance = view.price_noise.max(0.05).powi(2);
        let reservation = middle - lean * GAMMA * variance * time;
        let half = 0.5 * GAMMA * variance * time + (1.0 / GAMMA) * (1.0 + GAMMA / KAPPA).ln();

        let bid = |side: Side| {
            if view.excess(side) > MAX_EXCESS {
                return None;
            }
            // The bid on Down is an ask on Up, seen from the other side.
            let price = match side {
                Side::Up => reservation - half,
                Side::Down => 100.0 - (reservation + half),
            };
            let (_, best_ask) = view.top(side)?;
            let cents = (price.round() as i64).clamp(1, (best_ask - 1).clamp(1, 99));
            Some(Quote {
                side,
                action: Action::Buy,
                cents: cap_pair(view, side, cents, PAIR_CAP_CENTS)?,
                shares: ORDER_SHARES,
            })
        };
        Side::BOTH.into_iter().filter_map(bid).collect()
    }
}

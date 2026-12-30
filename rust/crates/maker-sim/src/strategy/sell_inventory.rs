use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::common::{asks, ORDER_SHARES};
use super::{About, Config, Quote, Strategy, View};

const SPLIT: f64 = 20.0;
/// Cents asked over the fair price.
const MARGIN: i64 = 2;

pub struct SellInventory;

impl Strategy for SellInventory {
    fn about(&self) -> About {
        About {
            id: "sell-inventory",
            name: "Sell the inventory",
            text: "Splits dollars into pairs, then offers each side two cents above its \
                   fair price.",
            kind: StrategyKind::Making,
        }
    }

    fn config(&self) -> Config {
        Config {
            split_pairs: SPLIT,
            ..Config::default()
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        vec![
            ("order shares", json!(ORDER_SHARES)),
            ("pairs split", json!(SPLIT)),
            ("asked over fair price in cents", json!(MARGIN)),
        ]
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        asks(view, |side, best_bid, _| {
            Some((view.fair_cents(side)? + MARGIN).max(best_bid + 1))
        })
    }
}

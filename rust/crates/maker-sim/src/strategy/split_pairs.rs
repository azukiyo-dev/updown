use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;
use updown_core::Side;

use super::common::{asks, ORDER_SHARES};
use super::{About, Config, Quote, Strategy, View};

const SPLIT: f64 = 100.0;

pub struct SplitPairs;

impl Strategy for SplitPairs {
    fn about(&self) -> About {
        About {
            id: "split-pairs",
            name: "Sell split pairs",
            text: "Splits dollars into pairs when a market opens and offers both sides at \
                   the best ask.",
            kind: StrategyKind::Making,
        }
    }

    fn config(&self) -> Config {
        Config {
            every_ms: 500,
            on_book_change: false,
            split_pairs: SPLIT,
            ..Config::default()
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        vec![
            ("order shares", json!(ORDER_SHARES)),
            ("pairs split", json!(SPLIT)),
        ]
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        // Both books must be open for a pair to be worth more than a dollar.
        let open = Side::BOTH
            .into_iter()
            .all(|side| view.top(side).is_some_and(|(bid, ask)| ask > 1 && bid < 99));
        if !open {
            return Vec::new();
        }
        asks(view, |_, _, best_ask| Some(best_ask))
    }
}

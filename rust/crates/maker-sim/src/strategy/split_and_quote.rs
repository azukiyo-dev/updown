use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::pair_with_asks::{bids_and_asks, settings};
use super::{About, Config, Quote, Strategy, View};

const SPLIT: f64 = 10.0;

pub struct SplitAndQuote;

impl Strategy for SplitAndQuote {
    fn about(&self) -> About {
        About {
            id: "split-and-quote",
            name: "Split and quote",
            text: "Splits dollars into pairs when a market opens, so it can offer both sides \
                   at once while it also bids.",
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
        let mut settings = settings();
        settings.push(("pairs split", json!(SPLIT)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        bids_and_asks(view)
    }
}

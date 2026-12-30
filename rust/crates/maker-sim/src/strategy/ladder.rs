use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::common::Bids;
use super::{About, Quote, Strategy, View};

const LEVELS: i64 = 3;

pub struct Ladder;

impl Strategy for Ladder {
    fn about(&self) -> About {
        About {
            id: "ladder",
            name: "Ladder",
            text: "Two-sided quotes spread over three prices: the best bid and the two \
                   cents under it.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = Bids::default().settings();
        settings.push(("price levels", json!(LEVELS)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        let top = Bids::default().at_best_bid(view);
        top.into_iter()
            .flat_map(|quote| {
                (0..LEVELS).map(move |step| Quote {
                    cents: quote.cents - step,
                    ..quote
                })
            })
            .filter(|quote| quote.cents >= 1)
            .collect()
    }
}

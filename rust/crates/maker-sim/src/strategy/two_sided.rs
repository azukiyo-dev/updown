use serde_json::Value;
use updown_core::runfiles::StrategyKind;

use super::common::Bids;
use super::{About, Quote, Strategy, View};

/// The simplest market maker, and the base of several others.
pub struct TwoSided;

impl Strategy for TwoSided {
    fn about(&self) -> About {
        About {
            id: "two-sided",
            name: "Two-sided quotes",
            text: "Waits at the best bid on Up and on Down, and keeps the two sides close \
                   to even.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        Bids::default().settings()
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        Bids::default().at_best_bid(view)
    }
}

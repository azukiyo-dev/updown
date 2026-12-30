use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::common::{asks, Bids};
use super::{About, Quote, Strategy, View};

/// Cents asked over the average price paid.
const MARGIN: i64 = 2;

pub struct PairWithAsks;

/// Two-sided bids, and asks on what is held.
pub(super) fn bids_and_asks(view: &View) -> Vec<Quote> {
    let mut quotes = Bids::default().at_best_bid(view);
    quotes.extend(asks(view, |side, best_bid, _| {
        Some((view.average_cents(side) + MARGIN).max(best_bid + 1))
    }));
    quotes
}

pub(super) fn settings() -> Vec<(&'static str, Value)> {
    let mut settings = Bids::default().settings();
    settings.push(("asked over cost in cents", json!(MARGIN)));
    settings
}

impl Strategy for PairWithAsks {
    fn about(&self) -> About {
        About {
            id: "pair-with-asks",
            name: "Buy and sell back",
            text: "Bids on both sides and offers what it holds two cents above what it paid.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        settings()
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        bids_and_asks(view)
    }
}

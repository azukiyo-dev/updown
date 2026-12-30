use serde_json::Value;
use updown_core::runfiles::StrategyKind;
use updown_core::Side;

use super::common::Bids;
use super::{About, Quote, Strategy, View};

pub struct MicroPrice;

/// The price between bid and ask, pulled towards the side with fewer shares waiting.
fn micro_price(view: &View, side: Side, bid: i64, ask: i64) -> i64 {
    let book = view.book(side);
    let (bid_size, ask_size) = (book.bid_size(bid), book.ask_size(ask));
    if bid_size + ask_size > 0.0 {
        let weighted = bid as f64 * ask_size + ask as f64 * bid_size;
        (weighted / (bid_size + ask_size)).round() as i64
    } else {
        (bid + ask) / 2
    }
}

impl Strategy for MicroPrice {
    fn about(&self) -> About {
        About {
            id: "micro-price",
            name: "Micro price",
            text: "Bids one cent under the price that the sizes at the top of the book point \
                   to.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        Bids::default().settings()
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        Bids::default().quotes(view, |side, bid, ask| {
            Some(micro_price(view, side, bid, ask) - 1)
        })
    }
}

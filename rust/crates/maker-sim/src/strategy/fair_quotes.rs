use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::common::Bids;
use super::{About, Quote, Strategy, View};

/// It only quotes when the fair price and the middle of the book are this far apart.
const GAP_CENTS: i64 = 5;

pub struct FairQuotes;

impl Strategy for FairQuotes {
    fn about(&self) -> About {
        About {
            id: "fair-quotes",
            name: "Around the fair price",
            text: "In the last minute, bids one cent under the fair price when the book is \
                   at least five cents away from it.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = Bids::default().settings();
        settings.push(("smallest gap in cents", json!(GAP_CENTS)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        Bids::default().quotes(view, |side, bid, ask| {
            let middle = (bid + ask) / 2;
            let fair = view.late_fair_cents(side)?;
            ((fair - middle).abs() >= GAP_CENTS).then_some(fair - 1)
        })
    }
}

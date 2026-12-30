use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::common::Bids;
use super::{About, Config, Quote, Strategy, View};

const LAST_SECONDS: i64 = 180;
const FAVOURITE_CENTS: i64 = 75;

pub struct LateFavorite;

impl LateFavorite {
    const BIDS: Bids = Bids {
        min_spread: 2,
        max_excess: f64::INFINITY,
        pair_cap: 100,
    };
}

impl Strategy for LateFavorite {
    fn about(&self) -> About {
        About {
            id: "late-favorite",
            name: "Late favorite",
            text: "In the last three minutes, bids for a side that is already at 75 cents \
                   or more.",
            kind: StrategyKind::Price,
        }
    }

    fn config(&self) -> Config {
        Config {
            every_ms: 250,
            on_book_change: false,
            cancel_on_oracle_move: true,
            ..Config::default()
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = Self::BIDS.settings();
        settings.push(("last seconds", json!(LAST_SECONDS)));
        settings.push(("favorite from cents", json!(FAVOURITE_CENTS)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        if view.seconds_left > LAST_SECONDS {
            return Vec::new();
        }
        Self::BIDS.quotes(view, |side, bid, ask| {
            let chance = view.late_fair_cents(side).unwrap_or((bid + ask) / 2);
            (chance >= FAVOURITE_CENTS).then_some(bid)
        })
    }
}

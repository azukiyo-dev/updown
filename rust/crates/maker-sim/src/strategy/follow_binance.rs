use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;

use super::common::Bids;
use super::{About, Config, Quote, Strategy, View};

const MOVE_BPS: f64 = 5.0;

pub struct FollowBinance;

impl Strategy for FollowBinance {
    fn about(&self) -> About {
        About {
            id: "follow-binance",
            name: "Follow Binance",
            text: "Two-sided quotes that drop one side as soon as the Binance price jumps \
                   against it.",
            kind: StrategyKind::Making,
        }
    }

    fn config(&self) -> Config {
        Config {
            cancel_on_binance_bps: MOVE_BPS,
            ..Config::default()
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = Bids::default().settings();
        settings.push(("Binance move in basis points", json!(MOVE_BPS)));
        settings.push(("over seconds", json!(2)));
        settings.push(("side left out for seconds", json!(1.5)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        Bids::default().at_best_bid(view)
    }
}

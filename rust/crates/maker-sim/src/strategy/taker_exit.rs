use serde_json::{json, Value};
use updown_core::runfiles::StrategyKind;
use updown_core::Side;

use super::common::{Bids, ORDER_SHARES};
use super::{About, Quote, Strategy, View};

const LAST_SECONDS: i64 = 60;
/// It only sells when more than this many shares have no pair.
const EXCESS: f64 = 2.0 * ORDER_SHARES;
/// Most it accepts to lose on each share, in cents.
const MAX_LOSS: i64 = 3;

pub struct TakerExit;

impl Strategy for TakerExit {
    fn about(&self) -> About {
        About {
            id: "taker-exit",
            name: "Sell the extra side",
            text: "Two-sided quotes that, in the last minute, sell unpaired shares at once \
                   when the loss is small.",
            kind: StrategyKind::Making,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = Bids::default().settings();
        settings.push(("sells in the last seconds", json!(LAST_SECONDS)));
        settings.push(("unpaired shares before selling", json!(EXCESS)));
        settings.push(("most lost per share in cents", json!(MAX_LOSS)));
        settings
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        Bids::default().at_best_bid(view)
    }

    fn take(&self, view: &View) -> Option<(Side, f64)> {
        if view.seconds_left > LAST_SECONDS {
            return None;
        }
        let side = Side::BOTH
            .into_iter()
            .find(|&side| view.excess(side) > EXCESS)?;
        let best_bid = view.book(side).best_bid_cents()?;
        (view.average_cents(side) - best_bid <= MAX_LOSS)
            .then(|| (side, view.excess(side).min(ORDER_SHARES)))
    }
}

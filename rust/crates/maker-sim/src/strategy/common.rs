//! What most strategies share: a bid on each side, an ask on what is held, and the rule
//! that keeps a pair of shares from costing a dollar or more.

use serde_json::{json, Value};
use updown_core::rules::MIN_ORDER_SHARES;
use updown_core::{Action, Side};

use super::{Quote, View};

pub const ORDER_SHARES: f64 = MIN_ORDER_SHARES;
/// Highest total price of one Up and one Down share that a pair may be completed at.
pub const PAIR_CAP_CENTS: i64 = 97;

/// Lowers a bid on the side that is behind, so that the pair stays under `cap`. `None` when
/// no price can do it. A cap of 100 or more turns the rule off.
pub fn cap_pair(view: &View, side: Side, cents: i64, cap: i64) -> Option<i64> {
    let other = view.average_cents(side.other());
    if cap >= 100 || view.excess(side) >= 0.0 || other <= 0 {
        return Some(cents);
    }
    let room = cap - other;
    (room >= 1).then(|| cents.min(room))
}

/// The rules of a bid on each side.
pub struct Bids {
    /// A book narrower than this is left alone.
    pub min_spread: i64,
    /// Stops buying a side that leads the other by more than this many shares.
    pub max_excess: f64,
    pub pair_cap: i64,
}

impl Default for Bids {
    fn default() -> Self {
        Bids {
            min_spread: 2,
            max_excess: 15.0,
            pair_cap: PAIR_CAP_CENTS,
        }
    }
}

impl Bids {
    /// One bid per side, at the price `price(side, best_bid, best_ask)` gives. It stays
    /// under the best ask.
    pub fn quotes(&self, view: &View, price: impl Fn(Side, i64, i64) -> Option<i64>) -> Vec<Quote> {
        let bid = |side: Side| {
            let (best_bid, best_ask) = view.top(side)?;
            if best_ask - best_bid < self.min_spread
                || best_ask <= 1
                || view.excess(side) > self.max_excess
            {
                return None;
            }
            let ceiling = (best_ask - 1).clamp(1, 99);
            let cents = price(side, best_bid, best_ask)?.clamp(1, ceiling);
            Some(Quote {
                side,
                action: Action::Buy,
                cents: cap_pair(view, side, cents, self.pair_cap)?,
                shares: ORDER_SHARES,
            })
        };
        Side::BOTH.into_iter().filter_map(bid).collect()
    }

    pub fn at_best_bid(&self, view: &View) -> Vec<Quote> {
        self.quotes(view, |_, best_bid, _| Some(best_bid))
    }

    pub fn settings(&self) -> Vec<(&'static str, Value)> {
        let mut settings = vec![
            ("order shares", json!(ORDER_SHARES)),
            ("smallest spread in cents", json!(self.min_spread)),
        ];
        if self.max_excess.is_finite() {
            settings.push(("most unpaired shares", json!(self.max_excess)));
        }
        if self.pair_cap < 100 {
            settings.push(("most paid for a pair in cents", json!(self.pair_cap)));
        }
        settings
    }
}

/// One ask per side on the shares held, at the price `price(side, best_bid, best_ask)`
/// gives. It stays over the best bid.
pub fn asks(view: &View, price: impl Fn(Side, i64, i64) -> Option<i64>) -> Vec<Quote> {
    let ask = |side: Side| {
        if view.held(side) < 1.0 {
            return None;
        }
        let (best_bid, best_ask) = view.top(side)?;
        if best_ask <= 1 || best_bid >= 99 {
            return None;
        }
        Some(Quote {
            side,
            action: Action::Sell,
            cents: price(side, best_bid, best_ask)?.clamp(best_bid + 1, 99),
            shares: ORDER_SHARES.min(view.held(side).floor()),
        })
    };
    Side::BOTH.into_iter().filter_map(ask).collect()
}

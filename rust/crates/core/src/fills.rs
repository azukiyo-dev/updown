//! When would a waiting order have been filled? We never see our own order in the book, so
//! each one remembers how many shares were in front of it.

use crate::{Action, Side};

/// Time for an order or a cancellation to reach the exchange.
pub const SEND_MS: i64 = 50;
/// Time before an order that arrived can be filled.
pub const LIVE_MS: i64 = 80;
/// Time for a cancellation that arrived to take effect.
pub const CANCEL_MS: i64 = 200;
/// At a price where nobody waited, this many shares are assumed to arrive before ours.
pub const NEW_LEVEL_QUEUE: f64 = 20.0;

/// How orders are assumed to be filled. The default is what the constants above say.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Model {
    pub send_ms: i64,
    pub live_ms: i64,
    pub cancel_ms: i64,
    pub new_level_queue: f64,
    /// The shares shown in front of an order are multiplied by this.
    pub queue_factor: f64,
    /// False: an order is only filled when a trade goes through its price.
    pub fills_at_price: bool,
}

impl Default for Model {
    fn default() -> Self {
        Model {
            send_ms: SEND_MS,
            live_ms: LIVE_MS,
            cancel_ms: CANCEL_MS,
            new_level_queue: NEW_LEVEL_QUEUE,
            queue_factor: 1.0,
            fills_at_price: true,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Order {
    pub side: Side,
    pub action: Action,
    pub cents: i64,
    pub shares: f64,
    pub filled: f64,
    /// Shares in front of this order.
    pub ahead: f64,
    pub decided_ms: i64,
    live_ms: i64,
    new_level: bool,
    /// Set once the order has been accepted as a waiting order.
    checked: bool,
    cancel_ms: Option<i64>,
}

impl Order {
    pub fn left(&self) -> f64 {
        self.shares - self.filled
    }

    pub fn is_cancelled(&self) -> bool {
        self.cancel_ms.is_some()
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Fill {
    pub side: Side,
    pub action: Action,
    pub cents: i64,
    pub shares: f64,
}

/// The orders of one strategy.
#[derive(Default)]
pub struct Orders {
    list: Vec<Order>,
    model: Model,
}

impl Orders {
    pub fn with_model(model: Model) -> Orders {
        Orders {
            list: Vec::new(),
            model,
        }
    }

    /// `shown` is the size already waiting at this price.
    pub fn place(
        &mut self,
        side: Side,
        action: Action,
        cents: i64,
        shares: f64,
        shown: f64,
        now_ms: i64,
    ) {
        self.list.push(Order {
            side,
            action,
            cents,
            shares,
            filled: 0.0,
            ahead: shown * self.model.queue_factor,
            decided_ms: now_ms,
            live_ms: now_ms + self.model.send_ms + self.model.live_ms,
            new_level: shown <= 0.0,
            checked: false,
            cancel_ms: None,
        });
    }

    /// Orders that have not been asked to cancel.
    pub fn resting(&self) -> impl Iterator<Item = &Order> {
        self.list.iter().filter(|o| !o.is_cancelled())
    }

    /// Asks to cancel the orders that `pick` chooses. Returns them.
    pub fn cancel(&mut self, now_ms: i64, pick: impl Fn(&Order) -> bool) -> Vec<Order> {
        let mut cancelled = Vec::new();
        let effective_ms = now_ms + self.model.send_ms + self.model.cancel_ms;
        for order in &mut self.list {
            if !order.is_cancelled() && pick(order) {
                order.cancel_ms = Some(effective_ms);
                cancelled.push(order.clone());
            }
        }
        cancelled
    }

    /// Forgets the orders that are cancelled for good.
    pub fn purge(&mut self, now_ms: i64) {
        self.list
            .retain(|o| o.cancel_ms.is_none_or(|at| now_ms < at) && o.left() > 0.0);
    }

    pub fn clear(&mut self) {
        self.list.clear();
    }

    /// An order that would trade at once when it arrives is refused: it was meant to wait.
    /// Call it when the book of `side` changes. Returns the refused orders.
    pub fn refuse_crossing(
        &mut self,
        side: Side,
        best_bid: Option<i64>,
        best_ask: Option<i64>,
        now_ms: i64,
    ) -> Vec<Order> {
        let mut refused = Vec::new();
        self.list.retain_mut(|order| {
            if order.side != side || order.checked || now_ms < order.live_ms {
                return true;
            }
            let crosses = match order.action {
                Action::Buy => best_ask.is_some_and(|ask| order.cents >= ask),
                Action::Sell => best_bid.is_some_and(|bid| order.cents <= bid),
            };
            order.checked = true;
            if crosses {
                refused.push(order.clone());
            }
            !crosses
        });
        refused
    }

    /// The level now shows `shown` shares, so no more than that can be in front.
    pub fn shorten_queue(&mut self, side: Side, action: Action, cents: i64, shown: f64) {
        let shown = shown * self.model.queue_factor;
        for order in &mut self.list {
            if order.side == side && order.action == action && order.cents == cents {
                order.ahead = order.ahead.min(shown.max(0.0));
            }
        }
    }

    /// A public trade of `shares` of `side`. `taker` is what the one who took did.
    ///
    /// Buying Up at 60 cents and selling Down at 40 cents meet in the same book, so the
    /// trade is also looked at from the other side.
    pub fn on_trade(
        &mut self,
        side: Side,
        cents: i64,
        shares: f64,
        taker: Action,
        at_ms: i64,
    ) -> Vec<Fill> {
        let mut fills = Vec::new();
        let model = self.model;
        for (side, cents, taker) in [
            (side, cents, taker),
            (side.other(), 100 - cents, taker.other()),
        ] {
            for order in &mut self.list {
                let gone = order.cancel_ms.is_some_and(|at| at_ms >= at);
                // A taker who buys meets the sellers, and the other way round.
                if order.side != side
                    || order.action != taker.other()
                    || order.left() <= 0.0
                    || at_ms < order.live_ms
                    || gone
                {
                    continue;
                }
                let traded_through = match order.action {
                    Action::Buy => order.cents > cents,
                    Action::Sell => order.cents < cents,
                };
                let got = if traded_through {
                    shares.min(order.left())
                } else if order.cents == cents && model.fills_at_price {
                    let beyond_queue = (shares - order.ahead).max(0.0);
                    order.ahead = (order.ahead - shares).max(0.0);
                    let hidden = if order.new_level {
                        model.new_level_queue
                    } else {
                        0.0
                    };
                    (beyond_queue - hidden).max(0.0).min(order.left())
                } else {
                    0.0
                };
                if got > 0.0 {
                    order.filled += got;
                    fills.push(Fill {
                        side: order.side,
                        action: order.action,
                        cents: order.cents,
                        shares: got,
                    });
                }
            }
        }
        self.list.retain(|o| o.left() > 0.0);
        fills
    }
}

#[cfg(test)]
mod tests;

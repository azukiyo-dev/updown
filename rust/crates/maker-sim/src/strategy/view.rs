//! What a strategy sees when it is asked for its orders.

use updown_core::book::Book;
use updown_core::Side;

/// Middle of the best prices, leaning towards the side with fewer shares waiting.
pub fn weighted_middle(book: &Book) -> Option<i64> {
    let (bid, ask) = (book.best_bid_cents()?, book.best_ask_cents()?);
    let (waiting_bid, waiting_ask) = (book.bid_size(bid), book.ask_size(ask));
    let total = waiting_bid + waiting_ask;
    if total <= 0.0 {
        return Some((bid + ask) / 2);
    }
    let weighted = bid as f64 * waiting_ask + ask as f64 * waiting_bid;
    Some((weighted / total).round() as i64)
}

/// Arrays go Up then Down.
pub struct View<'a> {
    pub books: [&'a Book; 2],
    pub seconds_left: i64,
    pub market_seconds: i64,
    pub shares: [f64; 2],
    pub costs: [f64; 2],
    /// How much the middle price of Up moves in one second, in cents.
    pub price_noise: f64,
    /// Chance of Up from the price model, when it can be computed.
    pub chance_up: Option<f64>,
    /// True once prices of the last minute have been seen.
    pub window_started: bool,
}

impl View<'_> {
    pub fn book(&self, side: Side) -> &Book {
        self.books[side.index()]
    }

    /// Best bid and best ask in cents.
    pub fn top(&self, side: Side) -> Option<(i64, i64)> {
        let book = self.book(side);
        Some((book.best_bid_cents()?, book.best_ask_cents()?))
    }

    pub fn held(&self, side: Side) -> f64 {
        self.shares[side.index()]
    }

    /// Shares of this side that have no share of the other side to pair with. Negative when
    /// the other side is ahead.
    pub fn excess(&self, side: Side) -> f64 {
        self.held(side) - self.held(side.other())
    }

    /// Average price paid for this side, 0 when nothing is held.
    pub fn average_cents(&self, side: Side) -> i64 {
        let i = side.index();
        if self.shares[i] > 0.0 {
            (self.costs[i] / self.shares[i] * 100.0).round() as i64
        } else {
            0
        }
    }

    /// Fair price of a side in cents. Before the last minute it only looks at the last price.
    pub fn fair_cents(&self, side: Side) -> Option<i64> {
        let up = (self.chance_up? * 100.0).round() as i64;
        Some(match side {
            Side::Up => up,
            Side::Down => 100 - up,
        })
    }

    /// Fair price of a side, only once the last minute has begun.
    pub fn late_fair_cents(&self, side: Side) -> Option<i64> {
        self.fair_cents(side).filter(|_| self.window_started)
    }
}

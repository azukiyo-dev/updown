use std::collections::VecDeque;

use updown_core::book::Book;
use updown_core::market::Market;

use crate::strategy::weighted_middle;

const NOISE_SAMPLE_MS: i64 = 250;
const NOISE_WINDOW_MS: i64 = 60_000;

/// The market that is open now.
pub(super) struct OpenMarket {
    pub market: Market,
    pub books: [Book; 2],
    /// The price to beat.
    pub strike: Option<f64>,
    middles: VecDeque<(i64, f64)>,
    pub noise: f64,
    /// The best bid of each side and since when it is there.
    best_bids: [(Option<i64>, i64); 2],
    /// Weighted middle price of Up.
    weighted: Option<i64>,
}

impl OpenMarket {
    pub fn new(market: Market) -> OpenMarket {
        OpenMarket {
            market,
            books: Default::default(),
            strike: None,
            middles: VecDeque::new(),
            noise: 1.0,
            best_bids: [(None, 0); 2],
            weighted: None,
        }
    }

    /// To call after each change of the books. True when the weighted middle price of Up
    /// moved by a cent or more.
    pub fn note_top(&mut self, now_ms: i64) -> bool {
        for (book, best) in self.books.iter().zip(&mut self.best_bids) {
            let bid = book.best_bid_cents();
            if bid != best.0 {
                *best = (bid, now_ms);
            }
        }
        if !self.books.iter().all(Book::is_ready) {
            return false;
        }
        let weighted = weighted_middle(&self.books[0]);
        let moved = weighted.is_some() && weighted != self.weighted;
        self.weighted = weighted.or(self.weighted);
        moved
    }

    /// For how long each best bid has been at its price.
    pub fn bid_ages(&self, now_ms: i64) -> [i64; 2] {
        self.best_bids.map(|(_, since)| now_ms - since)
    }

    /// Middle price of Up in cents, rounded down.
    pub fn middle_cents(&self) -> Option<i64> {
        let up = &self.books[0];
        let (bid, ask) = (up.best_bid_cents()?, up.best_ask_cents()?);
        Some(bid + (ask - bid) / 2)
    }

    pub fn seconds_left(&self, now_ms: i64) -> i64 {
        self.market.end() - now_ms.div_euclid(1000)
    }

    /// Measures how much the middle price of Up moves in one second, in cents.
    pub fn sample_noise(&mut self, now_ms: i64) {
        if self
            .middles
            .back()
            .is_some_and(|(at, _)| now_ms - at < NOISE_SAMPLE_MS)
        {
            return;
        }
        let up = &self.books[0];
        let (Some(bid), Some(ask)) = (up.best_bid_cents(), up.best_ask_cents()) else {
            return;
        };
        self.middles.push_back((now_ms, (bid + ask) as f64 / 2.0));
        while self
            .middles
            .front()
            .is_some_and(|(at, _)| now_ms - at > NOISE_WINDOW_MS)
        {
            self.middles.pop_front();
        }
        self.noise = if self.middles.len() < 8 {
            1.0
        } else {
            let steps = self.middles.iter().zip(self.middles.iter().skip(1));
            let sum: f64 = steps
                .map(|((t0, m0), (t1, m1))| {
                    let seconds = ((t1 - t0) as f64 / 1000.0).max(0.05);
                    (m1 - m0).powi(2) / seconds
                })
                .sum();
            (sum / (self.middles.len() - 1) as f64)
                .sqrt()
                .clamp(0.05, 20.0)
        };
    }
}

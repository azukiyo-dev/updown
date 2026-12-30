use std::collections::VecDeque;

use updown_core::book::Book;
use updown_core::market::Market;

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
}

impl OpenMarket {
    pub fn new(market: Market) -> OpenMarket {
        OpenMarket {
            market,
            books: Default::default(),
            strike: None,
            middles: VecDeque::new(),
            noise: 1.0,
        }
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

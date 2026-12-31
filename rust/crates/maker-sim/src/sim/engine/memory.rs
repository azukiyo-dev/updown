//! What a strategy's orders have been through, for the rules that look back.

use std::collections::VecDeque;

/// A trade is judged this long after it.
const MARK_AFTER_MS: i64 = 10_000;
const MINUTE_MS: i64 = 60_000;

#[derive(Default)]
pub(super) struct Memory {
    /// When waiting bids were filled, oldest first.
    buys: VecDeque<i64>,
    /// How far the price has moved against recent trades, in cents.
    pub toxicity: f64,
    /// Trades to judge: when, whether a rise of Up is good for it, and the middle price
    /// of Up when it happened.
    marks: VecDeque<(i64, bool, i64)>,
    /// Since when the wanted orders differ from the waiting ones, by side and then by
    /// buying and selling.
    pub differs_since: [[Option<i64>; 2]; 2],
}

impl Memory {
    pub fn bought(&mut self, now_ms: i64) {
        self.buys.push_back(now_ms);
    }

    pub fn buys_last_minute(&mut self, now_ms: i64) -> u32 {
        while self.buys.front().is_some_and(|at| now_ms - at > MINUTE_MS) {
            self.buys.pop_front();
        }
        self.buys.len() as u32
    }

    pub fn traded(&mut self, now_ms: i64, good_if_up: bool, middle: i64) {
        self.marks
            .push_back((now_ms + MARK_AFTER_MS, good_if_up, middle));
    }

    /// Judges the trades that are old enough, and slowly forgets.
    pub fn judge(&mut self, now_ms: i64, middle: i64) {
        while let Some(&(due, good_if_up, then)) = self.marks.front() {
            if now_ms < due {
                break;
            }
            let against = if good_if_up {
                then - middle
            } else {
                middle - then
            };
            self.toxicity = 0.8 * self.toxicity + 0.2 * against.max(0) as f64;
            self.marks.pop_front();
        }
        self.toxicity *= 0.999;
    }

    /// The prices of the last market mean nothing for the next one.
    pub fn new_market(&mut self) {
        self.marks.clear();
        self.differs_since = Default::default();
    }
}

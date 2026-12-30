//! The fair chance that Up wins, from the oracle and the Binance spot price. Used to
//! decide whether to sell. Times are in seconds.
//!
//! A market is decided by the average of the oracle price over the last minute before
//! its end, compared with the same average before its start.

use std::collections::{BTreeMap, VecDeque};

use crate::math::{differences, phi, variance};

/// Seconds of the average.
const WINDOW: i64 = 60;
/// Sum of the squares of 1 to 59.
const SQUARES: f64 = 70_210.0;
/// Part of the move of Binance ahead of the oracle that the oracle is expected to follow.
const FOLLOWS: f64 = 0.45;
/// An oracle price arrives this long after the second it describes.
const ORACLE_DELAY_S: f64 = 1.5;
/// A second of Binance is used once it is over.
const BINANCE_DELAY_S: f64 = 1.0;
const SECONDS_KEPT: usize = 2_400;
const AVERAGES_KEPT: usize = 4_000;

#[derive(Default)]
pub struct Fair {
    /// Oracle price by second.
    oracle: BTreeMap<i64, f64>,
    /// Last Binance spot price of each second.
    binance: BTreeMap<i64, f64>,
    /// `(time_ms, value)` of the official averages.
    averages: VecDeque<(i64, f64)>,
}

fn keep(map: &mut BTreeMap<i64, f64>) {
    while map.len() > SECONDS_KEPT {
        map.pop_first();
    }
}

impl Fair {
    pub fn on_oracle(&mut self, second: i64, price: f64) {
        self.oracle.insert(second, price);
        keep(&mut self.oracle);
    }

    pub fn on_spot(&mut self, time_s: f64, price: f64) {
        self.binance.insert(time_s.floor() as i64, price);
        keep(&mut self.binance);
    }

    pub fn on_average(&mut self, time_ms: i64, value: f64) {
        self.averages.push_back((time_ms, value));
        while self.averages.len() > AVERAGES_KEPT {
            self.averages.pop_front();
        }
    }

    /// The price to beat of the market that started at `start_s`: the official average,
    /// or after 15 seconds the one rebuilt from the oracle prices.
    pub fn strike(&self, start_s: i64, now_s: f64) -> Option<f64> {
        let official = self
            .averages
            .iter()
            .filter(|(at, _)| *at <= start_s * 1000 && start_s * 1000 - at <= 90_000)
            .max_by_key(|(at, _)| *at)
            .map(|&(_, value)| value);
        official.or_else(|| {
            (now_s >= start_s as f64 + 15.0)
                .then(|| self.rebuilt_average(start_s))
                .flatten()
        })
    }

    /// The last price known at `second`, if it is at most 5 seconds older.
    fn oracle_before(&self, second: i64) -> Option<f64> {
        self.oracle
            .range(second - 5..second)
            .next_back()
            .map(|(_, &price)| price)
    }

    /// Prices of the seconds `from..=to`, holes filled with the price before.
    fn filled(&self, from: i64, to: i64) -> Vec<(i64, f64)> {
        let mut last = None;
        (from..=to)
            .filter_map(|second| {
                last = self
                    .oracle
                    .get(&second)
                    .copied()
                    .or(last)
                    .or_else(|| self.oracle_before(second));
                last.map(|price| (second, price))
            })
            .collect()
    }

    fn rebuilt_average(&self, start_s: i64) -> Option<f64> {
        let (from, to) = (start_s - WINDOW - 2, start_s - 3);
        let real = self.oracle.range(from..=to).count();
        let prices = self.filled(from, to);
        (real >= 50 && prices.len() as i64 == WINDOW)
            .then(|| prices.iter().map(|(_, p)| p).sum::<f64>() / prices.len() as f64)
    }

    fn binance_at(&self, second: i64, now_s: f64) -> Option<f64> {
        (second as f64 <= now_s - BINANCE_DELAY_S)
            .then(|| self.binance.get(&second).copied())
            .flatten()
    }

    /// The last finished second of Binance: `(second, price)`, only if it is recent.
    fn binance_now(&self, now_s: f64) -> Option<(i64, f64)> {
        let newest = (now_s - BINANCE_DELAY_S).floor() as i64;
        self.binance
            .range(..=newest)
            .next_back()
            .map(|(&second, &price)| (second, price))
            .filter(|(second, _)| now_s - *second as f64 <= 3.0)
    }

    /// Mean of Binance minus oracle over the minute up to `second`.
    fn usual_gap(&self, second: i64, now_s: f64) -> Option<f64> {
        let gaps: Vec<f64> = (second - 60..=second)
            .filter_map(|s| Some(self.binance_at(s, now_s)? - self.oracle.get(&s)?))
            .collect();
        (gaps.len() >= 30).then(|| gaps.iter().sum::<f64>() / gaps.len() as f64)
    }

    /// Chance of Up for the market that ends at `end_s` with this price to beat.
    pub fn chance_up(&self, end_s: i64, strike: f64, now_s: f64) -> Option<f64> {
        if end_s as f64 - now_s > 62.0 {
            self.before_the_window(end_s, strike, now_s)
        } else {
            self.in_the_window(end_s, strike, now_s)
        }
    }

    fn before_the_window(&self, end_s: i64, strike: f64, now_s: f64) -> Option<f64> {
        let newest = (now_s - ORACLE_DELAY_S).floor() as i64;
        let seconds_to_window = (end_s - WINDOW - 2) - newest;
        if seconds_to_window < 1 {
            return None;
        }
        let (&at, &spot) = self.oracle.range(newest - 5..=newest).next_back()?;
        let recent: Vec<f64> = self
            .oracle
            .range(newest - 240..=newest)
            .map(|(_, &p)| p)
            .collect();
        let long: Vec<f64> = {
            let mut last = None;
            (newest - 900..=newest)
                .filter_map(|s| {
                    last = self.oracle.get(&s).copied().or(last);
                    last
                })
                .collect()
        };
        if recent.len() < 100 || long.len() < 720 {
            return None;
        }
        // Variance of one second from moves over one second, and over thirty.
        let near = variance(&differences(&recent, 1));
        let far = variance(&differences(&long, 30)) / 30.0;
        if near <= 0.0 || far <= 0.0 {
            return None;
        }
        let ahead = match (self.binance_now(now_s), self.usual_gap(at, now_s)) {
            (Some((_, binance)), Some(usual)) => binance - spot - usual,
            _ => 0.0,
        };
        let window = WINDOW as f64;
        let distance = window * (spot + FOLLOWS * ahead - strike);
        let spread = window * window * seconds_to_window as f64 * far + SQUARES * near;
        Some(phi((distance / spread.sqrt()).clamp(-8.0, 8.0)))
    }

    fn in_the_window(&self, end_s: i64, strike: f64, now_s: f64) -> Option<f64> {
        let (from, to) = (end_s - WINDOW - 2, end_s - 3);
        let received = self.oracle.range(from..=to).next_back().map(|(&s, _)| s);
        let expected = (now_s - ORACLE_DELAY_S).floor() as i64;
        let newest = to.min(expected.max(received.unwrap_or(-1)));
        let known = self.filled(from, newest);
        let before: Vec<f64> = self
            .oracle
            .range(end_s - 300..end_s - 62)
            .map(|(_, &p)| p)
            .collect();
        let &(last, spot) = known.last()?;
        if before.len() < 100 {
            return None;
        }
        let deviation = variance(&differences(&before, 1)).sqrt();
        let seen: f64 = known.iter().map(|(_, p)| p).sum();
        let left = WINDOW - known.len() as i64;
        if left <= 0 || deviation <= 0.0 {
            let won = seen / known.len() as f64 >= strike;
            return Some(if won { 1.0 } else { 0.0 });
        }
        let gap = self
            .binance_now(now_s)
            .and_then(|(_, binance)| Some((binance, self.usual_gap(last, now_s)?)));
        // What the seconds still to come are expected to add to the sum.
        let rest: f64 = match gap {
            Some((binance, usual)) => (1..=left)
                .map(|step| {
                    let second = last + step - 3;
                    let price = (second as f64 <= now_s - 0.5)
                        .then(|| self.binance_at(second, now_s))
                        .flatten()
                        .unwrap_or(binance);
                    spot + FOLLOWS * (price - spot - usual)
                })
                .sum(),
            None => left as f64 * spot,
        };
        let m = left as f64;
        let spread = deviation * deviation * m * (m + 1.0) * (2.0 * m + 1.0) / 6.0;
        let distance = seen + rest - WINDOW as f64 * strike;
        Some(phi((distance / spread.sqrt()).clamp(-8.0, 8.0)))
    }
}

#[cfg(test)]
mod tests;

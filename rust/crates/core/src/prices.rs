//! What the price feeds have said so far.

use std::collections::{BTreeMap, VecDeque};

const SPOT_KEPT_MS: i64 = 130_000;
const AVERAGES_KEPT_MS: i64 = 2_400_000;
const BINANCE_KEPT_MS: i64 = 10_000;
/// An official average older than this cannot stand for the value at a given time.
const AVERAGE_MAX_AGE_MS: i64 = 10_000;
/// The result uses the prices from 62 to 2 seconds before a time.
const WINDOW_FROM_MS: i64 = 62_000;
const WINDOW_TO_MS: i64 = 2_000;

#[derive(Default)]
pub struct Prices {
    /// Oracle prices with the time they arrived.
    oracle: VecDeque<(i64, f64)>,
    /// Official averages with the time they describe.
    averages: BTreeMap<i64, f64>,
    binance: VecDeque<(i64, f64)>,
    noise: f64,
}

impl Prices {
    /// Adds an oracle price seen at `now_ms` (see `oracle::seen_at`). Returns whether it
    /// went up, or `None` when it did not move. A price older than the last one is ignored.
    pub fn add_oracle(&mut self, now_ms: i64, price: f64) -> Option<bool> {
        let last = self.oracle.back().copied();
        if last.is_some_and(|(at, _)| now_ms < at) {
            return None;
        }
        match last {
            // A first guess that fits an asset of any price, refined by each new price.
            None => self.noise = (price * 5e-5).min(3.0),
            Some((at, previous)) => {
                let seconds = ((now_ms - at) as f64 / 1000.0).max(0.2);
                let step = (price - previous).abs() / seconds.sqrt();
                self.noise = 0.95 * self.noise + 0.05 * step;
            }
        }
        self.oracle.push_back((now_ms, price));
        while self
            .oracle
            .front()
            .is_some_and(|(at, _)| now_ms - at > SPOT_KEPT_MS)
        {
            self.oracle.pop_front();
        }
        last.filter(|(_, previous)| *previous != price)
            .map(|(_, previous)| price > previous)
    }

    pub fn add_average(&mut self, time_ms: i64, value: f64) {
        self.averages.insert(time_ms, value);
        let newest = self.averages.keys().next_back().copied().unwrap_or(0);
        while self
            .averages
            .keys()
            .next()
            .is_some_and(|t| newest - t > AVERAGES_KEPT_MS)
        {
            self.averages.pop_first();
        }
    }

    pub fn add_binance(&mut self, now_ms: i64, price: f64) {
        self.binance.push_back((now_ms, price));
        while self
            .binance
            .front()
            .is_some_and(|(at, _)| now_ms - at > BINANCE_KEPT_MS)
        {
            self.binance.pop_front();
        }
    }

    /// Last oracle price.
    pub fn spot(&self) -> Option<f64> {
        self.oracle.back().map(|&(_, price)| price)
    }

    /// Typical move of the oracle price in one second, in dollars.
    pub fn noise(&self) -> f64 {
        self.noise
    }

    /// Last Binance price.
    pub fn binance_last(&self) -> Option<f64> {
        self.binance.back().map(|&(_, price)| price)
    }

    /// The Binance price as it was known at `time_ms`, within the few seconds kept.
    pub fn binance_at(&self, time_ms: i64) -> Option<f64> {
        let after = self.binance.partition_point(|&(at, _)| at <= time_ms);
        after.checked_sub(1).map(|i| self.binance[i].1)
    }

    /// Move of the Binance price over the last `window_ms`, in basis points.
    pub fn binance_move(&self, window_ms: i64) -> f64 {
        let Some(&(now, price)) = self.binance.back() else {
            return 0.0;
        };
        // The feed can send hundreds of prices a second: search rather than scan.
        let first = self.binance.partition_point(|(at, _)| now - at > window_ms);
        self.binance
            .get(first)
            .map_or(0.0, |&(_, before)| (price - before) / before * 1e4)
    }

    fn mean_before(&self, time_ms: i64, least: usize) -> Option<f64> {
        let range = time_ms - WINDOW_FROM_MS..=time_ms - WINDOW_TO_MS;
        let (count, sum) = self
            .oracle
            .iter()
            .filter(|(at, _)| range.contains(at))
            .fold((0, 0.0), |(n, sum), (_, price)| (n + 1, sum + price));
        (count >= least).then(|| sum / count as f64)
    }

    /// Average of the oracle prices already seen in the last minute of a market that ends at
    /// `end_ms`.
    pub fn window_mean(&self, end_ms: i64) -> Option<f64> {
        self.mean_before(end_ms, 1)
    }

    /// The 60 second average at `time_ms`: the official one, or else rebuilt from the oracle
    /// prices when at least 10 of them were seen.
    pub fn average_at(&self, time_ms: i64) -> Option<f64> {
        let official = self
            .averages
            .range(..=time_ms)
            .next_back()
            .filter(|(at, _)| time_ms - **at <= AVERAGE_MAX_AGE_MS)
            .map(|(_, &value)| value);
        official.or_else(|| self.mean_before(time_ms, 10))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn oracle_moves_are_reported() {
        let mut prices = Prices::default();
        assert_eq!(prices.add_oracle(0, 100.0), None);
        assert_eq!(prices.add_oracle(1000, 101.0), Some(true));
        assert_eq!(prices.add_oracle(2000, 101.0), None);
        assert_eq!(prices.add_oracle(3000, 100.5), Some(false));
        assert_eq!(prices.spot(), Some(100.5));
    }

    #[test]
    fn a_price_older_than_the_last_one_is_ignored() {
        let mut prices = Prices::default();
        prices.add_oracle(5000, 100.0);
        assert_eq!(prices.add_oracle(4000, 90.0), None);
        assert_eq!(prices.spot(), Some(100.0));
    }

    #[test]
    fn the_noise_starts_in_proportion_to_the_price() {
        let mut bitcoin = Prices::default();
        bitcoin.add_oracle(0, 90_000.0);
        assert_eq!(bitcoin.noise(), 3.0);
        let mut xrp = Prices::default();
        xrp.add_oracle(0, 2.0);
        assert!((xrp.noise() - 1e-4).abs() < 1e-12);
    }

    #[test]
    fn the_official_average_is_the_last_one_before_the_time() {
        let mut prices = Prices::default();
        prices.add_average(299_000, 10.0);
        prices.add_average(300_000, 11.0);
        prices.add_average(301_000, 12.0);
        assert_eq!(prices.average_at(300_000), Some(11.0));
        assert_eq!(prices.average_at(320_000), None);
        assert_eq!(prices.average_at(200_000), None);
    }

    #[test]
    fn without_an_official_average_it_is_rebuilt_from_ten_prices() {
        let mut prices = Prices::default();
        for second in 1..=9 {
            prices.add_oracle(second * 1000, 100.0);
        }
        assert_eq!(prices.average_at(60_000), None);
        prices.add_oracle(10_000, 110.0);
        assert_eq!(prices.average_at(60_000), Some(101.0));
    }

    #[test]
    fn the_window_is_from_62_to_2_seconds_before_the_end() {
        let mut prices = Prices::default();
        prices.add_oracle(237_000, 1.0);
        prices.add_oracle(238_000, 2.0);
        prices.add_oracle(298_000, 4.0);
        prices.add_oracle(299_000, 9.0);
        assert_eq!(prices.window_mean(300_000), Some(3.0));
    }

    #[test]
    fn binance_prices_can_be_read_back() {
        let mut prices = Prices::default();
        assert_eq!(prices.binance_last(), None);
        prices.add_binance(1000, 10.0);
        prices.add_binance(2000, 11.0);
        assert_eq!(prices.binance_last(), Some(11.0));
        assert_eq!(prices.binance_at(1999), Some(10.0));
        assert_eq!(prices.binance_at(2000), Some(11.0));
        assert_eq!(prices.binance_at(999), None);
    }

    #[test]
    fn the_binance_move_looks_back_over_the_window() {
        let mut prices = Prices::default();
        prices.add_binance(0, 1000.0);
        prices.add_binance(1500, 1001.0);
        prices.add_binance(2500, 1002.0);
        assert!((prices.binance_move(2000) - (1.0 / 1001.0) * 1e4).abs() < 1e-9);
        assert!((prices.binance_move(5000) - 20.0).abs() < 1e-9);
        prices.add_binance(20_000, 1002.0);
        assert_eq!(prices.binance_move(5000), 0.0);
    }
}

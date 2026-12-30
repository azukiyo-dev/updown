//! The order book of one token, built from snapshots and changes.

use std::collections::BTreeMap;

use crate::Action;

/// Prices are kept as whole millionths, so that no float is ever used as a key.
const UNIT: f64 = 1e6;
const CENT: i64 = 10_000;

pub fn to_cents(price: f64) -> i64 {
    (price * 100.0).round() as i64
}

pub fn from_cents(cents: i64) -> f64 {
    cents as f64 / 100.0
}

fn key(price: f64) -> i64 {
    (price * UNIT).round() as i64
}

#[derive(Clone, Debug, Default)]
pub struct Book {
    bids: BTreeMap<i64, f64>,
    asks: BTreeMap<i64, f64>,
    /// When the last message arrived. 0 before the first one.
    pub updated_ms: i64,
}

impl Book {
    pub fn is_ready(&self) -> bool {
        self.updated_ms > 0
    }

    /// Replaces the whole book. Levels are `(price, shares)`.
    pub fn snapshot(&mut self, bids: &[(f64, f64)], asks: &[(f64, f64)], now_ms: i64) {
        let load = |levels: &[(f64, f64)]| {
            levels
                .iter()
                .filter(|(_, shares)| *shares > 0.0)
                .map(|&(price, shares)| (key(price), shares))
                .collect()
        };
        self.bids = load(bids);
        self.asks = load(asks);
        self.updated_ms = now_ms;
    }

    /// Sets the new size of one level; 0 removes it. `Action::Buy` is the bid side.
    pub fn change(&mut self, side: Action, price: f64, shares: f64, now_ms: i64) {
        let levels = match side {
            Action::Buy => &mut self.bids,
            Action::Sell => &mut self.asks,
        };
        if shares > 0.0 {
            levels.insert(key(price), shares);
        } else {
            levels.remove(&key(price));
        }
        self.updated_ms = now_ms;
    }

    /// Bids as `(price, shares)`, best first.
    pub fn bids(&self) -> impl Iterator<Item = (f64, f64)> + '_ {
        self.bids
            .iter()
            .rev()
            .map(|(&k, &shares)| (k as f64 / UNIT, shares))
    }

    /// Asks as `(price, shares)`, best first.
    pub fn asks(&self) -> impl Iterator<Item = (f64, f64)> + '_ {
        self.asks
            .iter()
            .map(|(&k, &shares)| (k as f64 / UNIT, shares))
    }

    pub fn best_bid(&self) -> Option<(f64, f64)> {
        self.bids().next()
    }

    pub fn best_ask(&self) -> Option<(f64, f64)> {
        self.asks().next()
    }

    /// Best bid in whole cents, rounded down.
    pub fn best_bid_cents(&self) -> Option<i64> {
        self.bids.keys().next_back().map(|k| k.div_euclid(CENT))
    }

    /// Best ask in whole cents, rounded up.
    pub fn best_ask_cents(&self) -> Option<i64> {
        self.asks.keys().next().map(|k| (k + CENT - 1) / CENT)
    }

    /// Shares bid at this price in cents.
    pub fn bid_size(&self, cents: i64) -> f64 {
        let range = cents * CENT..(cents + 1) * CENT;
        self.bids.range(range).map(|(_, shares)| shares).sum()
    }

    /// Shares asked at this price in cents.
    pub fn ask_size(&self, cents: i64) -> f64 {
        let range = (cents - 1) * CENT + 1..=cents * CENT;
        self.asks.range(range).map(|(_, shares)| shares).sum()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn book() -> Book {
        let mut book = Book::default();
        book.snapshot(
            &[(0.40, 10.0), (0.42, 5.0), (0.41, 0.0)],
            &[(0.47, 3.0), (0.45, 7.0)],
            1,
        );
        book
    }

    #[test]
    fn a_snapshot_sorts_levels_and_drops_empty_ones() {
        let book = book();
        assert_eq!(book.best_bid(), Some((0.42, 5.0)));
        assert_eq!(book.best_ask(), Some((0.45, 7.0)));
        assert_eq!(
            book.bids().collect::<Vec<_>>(),
            vec![(0.42, 5.0), (0.40, 10.0)]
        );
        assert_eq!(
            (book.best_bid_cents(), book.best_ask_cents()),
            (Some(42), Some(45))
        );
    }

    #[test]
    fn a_change_sets_the_new_size_and_zero_removes_the_level() {
        let mut book = book();
        book.change(Action::Buy, 0.43, 2.0, 2);
        assert_eq!(book.best_bid(), Some((0.43, 2.0)));
        book.change(Action::Buy, 0.43, 8.0, 3);
        assert_eq!(book.bid_size(43), 8.0);
        book.change(Action::Buy, 0.43, 0.0, 4);
        assert_eq!(book.best_bid_cents(), Some(42));
        book.change(Action::Sell, 0.45, 0.0, 5);
        assert_eq!(book.best_ask_cents(), Some(47));
        assert_eq!(book.updated_ms, 5);
    }

    #[test]
    fn a_new_snapshot_forgets_the_old_levels() {
        let mut book = book();
        book.snapshot(&[(0.10, 1.0)], &[], 9);
        assert_eq!(book.best_bid_cents(), Some(10));
        assert_eq!(book.best_ask(), None);
    }

    #[test]
    fn finer_prices_keep_their_own_level() {
        let mut book = Book::default();
        book.snapshot(&[(0.991, 4.0), (0.99, 6.0)], &[(0.999, 2.0)], 1);
        assert_eq!(book.best_bid(), Some((0.991, 4.0)));
        assert_eq!(book.best_bid_cents(), Some(99));
        assert_eq!(book.bid_size(99), 10.0);
        assert_eq!(book.best_ask_cents(), Some(100));
        assert_eq!(book.ask_size(100), 2.0);
    }
}

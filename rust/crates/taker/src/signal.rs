//! Watches for sharp moves of the Binance futures price and describes each one with the
//! numbers the model reads. Times are in seconds here, as the model was trained.

use std::collections::BTreeMap;

use updown_core::Side;

use crate::book::{BookEvent, TokenBook};
use crate::math::{average_deviation, differences, phi, phi_inv, round_to, under, up_to, variance};
use crate::model::INPUTS;

/// A move is measured over this long.
const WINDOW_S: f64 = 0.25;
/// The time between the trade that shows the move and our look at the book.
const LOOK_S: f64 = 0.10;
/// One jump is looked at per step of this length.
const STEP_S: f64 = 0.010;
/// Size of a move that counts, in basis points.
const MOVE_BPS: std::ops::RangeInclusive<f64> = 1.0..=50.0;
/// Seconds before the end where jumps are looked at.
const WHEN: std::ops::RangeInclusive<f64> = 5.0..=285.0;
const WIDEST_SPREAD: f64 = 0.05;
/// The book must still lag behind the expected price by this much.
const SMALLEST_GAP: f64 = 0.06;
const ASKS: std::ops::RangeInclusive<f64> = 0.03..=0.97;
/// Levels of the book that are read.
const LEVELS: usize = 8;
const ORACLE_KEPT: usize = 400;
const TRADES_KEPT: usize = 250_000;
const TRADES_KEPT_S: f64 = 30.0;

/// A sharp move that the book has not followed yet.
#[derive(Debug)]
pub struct Jump {
    pub time_s: f64,
    /// The side the move favours.
    pub side: Side,
    pub seconds_left: f64,
    /// Best ask of that side.
    pub ask: f64,
    /// What the model reads, in the order of `model::NAMES`.
    pub numbers: [f64; INPUTS],
    /// Asks of that side as `(price, shares)`, best first.
    pub asks: Vec<(f64, f64)>,
}

/// Trades in the order they arrived, one list per column.
#[derive(Default)]
struct Trades {
    times: Vec<f64>,
    prices: Vec<f64>,
    /// Negative when the seller took.
    sizes: Vec<f64>,
}

impl Trades {
    fn add(&mut self, time_s: f64, price: f64, size: f64) {
        self.times.push(time_s);
        self.prices.push(price);
        self.sizes.push(size);
        if self.times.len() > TRADES_KEPT {
            let old = under(&self.times, time_s - TRADES_KEPT_S);
            self.times.drain(..old);
            self.prices.drain(..old);
            self.sizes.drain(..old);
        }
    }

    /// Price of the last trade up to `time_s`.
    fn price_at(&self, time_s: f64) -> Option<f64> {
        let after = up_to(&self.times, time_s);
        after.checked_sub(1).map(|i| self.prices[i])
    }
}

/// The books of the market that is open and what happened to them.
#[derive(Default)]
struct Market {
    end_s: f64,
    /// Up first.
    books: [TokenBook; 2],
    /// Exchange time of each book entry.
    messages: Vec<f64>,
    /// Exchange time of each new best bid or ask of Up, and those prices.
    changes: Vec<f64>,
    bids: Vec<f64>,
    asks: Vec<f64>,
    /// `(time, gap)` of the recent jumps, for moves up then down.
    bursts: [Vec<(f64, f64)>; 2],
}

/// Best bid and ask of Down seen as prices of Up, and the other way round.
fn mirrored((bid, ask): (f64, f64)) -> (f64, f64) {
    (round_to(1.0 - ask, 4), round_to(1.0 - bid, 4))
}

fn in_up_terms(side: Side, best: (f64, f64)) -> (f64, f64) {
    match side {
        Side::Up => best,
        Side::Down => mirrored(best),
    }
}

impl TokenBook {
    fn best(&self) -> Option<(f64, f64)> {
        Some((self.book.best_bid()?.0, self.book.best_ask()?.0))
    }
}

impl Market {
    /// The side whose book the exchange updated last.
    fn freshest(&self) -> Option<Side> {
        let [up, down] = &self.books;
        match (up.ready, down.ready) {
            (false, false) => None,
            (true, false) => Some(Side::Up),
            (false, true) => Some(Side::Down),
            (true, true) if up.time_s >= down.time_s => Some(Side::Up),
            (true, true) => Some(Side::Down),
        }
    }

    /// Best bid and ask of Up according to the freshest book.
    fn best(&self) -> Option<(f64, f64)> {
        let side = self.freshest()?;
        Some(in_up_terms(side, self.books[side.index()].best()?))
    }

    /// The first asks of a side, read from the freshest book.
    fn asks_of(&self, wanted: Side) -> Vec<(f64, f64)> {
        let Some(side) = self.freshest() else {
            return Vec::new();
        };
        let book = &self.books[side.index()].book;
        if side == wanted {
            book.asks().take(LEVELS).collect()
        } else {
            book.bids()
                .take(LEVELS)
                .map(|(price, shares)| (round_to(1.0 - price, 4), shares))
                .collect()
        }
    }

    fn on_book(&mut self, event: &BookEvent) {
        let side = match event {
            BookEvent::Photo { side, .. } | BookEvent::Changes { side, .. } => *side,
        };
        let token = &mut self.books[side.index()];
        if !token.apply(event) {
            return;
        }
        let time = token.time_s;
        let best = match event {
            BookEvent::Photo { .. } => token.best(),
            BookEvent::Changes { entries, best, .. } => {
                self.messages.extend(std::iter::repeat_n(time, *entries));
                *best
            }
        };
        let Some(best) = best else { return };
        let (bid, ask) = in_up_terms(side, best);
        if self.changes.is_empty()
            || (self.bids.last(), self.asks.last()) != (Some(&bid), Some(&ask))
        {
            self.changes.push(time);
            self.bids.push(bid);
            self.asks.push(ask);
        }
    }
}

#[derive(Default)]
pub struct Signal {
    futures: Trades,
    spot: Trades,
    /// Oracle price by second.
    oracle: BTreeMap<i64, f64>,
    market: Option<Market>,
    last_step: Option<i64>,
}

impl Signal {
    pub fn open(&mut self, end_s: f64) {
        self.market = Some(Market {
            end_s,
            ..Market::default()
        });
    }

    /// The books are no longer known.
    pub fn lost(&mut self) {
        if let Some(end_s) = self.market.as_ref().map(|m| m.end_s) {
            self.open(end_s);
        }
    }

    pub fn on_book(&mut self, event: &BookEvent) {
        if let Some(market) = &mut self.market {
            market.on_book(event);
        }
    }

    /// Best bid of a side according to the freshest book.
    pub fn best_bid(&self, side: Side) -> Option<f64> {
        let (bid, ask) = self.market.as_ref()?.best()?;
        Some(match side {
            Side::Up => bid,
            Side::Down => mirrored((bid, ask)).0,
        })
    }

    pub fn on_oracle(&mut self, second: i64, price: f64) {
        self.oracle.insert(second, price);
        while self.oracle.len() > ORACLE_KEPT {
            self.oracle.pop_first();
        }
    }

    pub fn on_spot(&mut self, time_s: f64, price: f64) {
        self.spot.add(time_s, price, 0.0);
    }

    /// Standard deviation of the price moves from one second to the next, over two minutes.
    fn volatility(&self, now_s: f64) -> Option<f64> {
        let now = now_s.floor() as i64;
        let prices: Vec<f64> = self
            .oracle
            .range(now - 121..=now)
            .map(|(_, &p)| p)
            .collect();
        (prices.len() >= 30).then(|| variance(&differences(&prices, 1)).sqrt())
    }

    /// Takes one futures trade. `size` is negative when the seller took. Returns the jump
    /// it shows, if it is worth asking the model about.
    pub fn on_trade(&mut self, time_s: f64, price: f64, size: f64, now_s: f64) -> Option<Jump> {
        self.futures.add(time_s, price, size);
        self.market.as_ref()?;
        let step = (time_s / STEP_S).floor() as i64;
        if self.last_step == Some(step) {
            return None;
        }
        let first = under(&self.futures.times, time_s - WINDOW_S);
        let before = *self.futures.prices.get(first)?;
        let moved = price - before;
        if !MOVE_BPS.contains(&(moved.abs() / price * 1e4)) {
            return None;
        }
        self.last_step = Some(step);
        let since = self.futures.times[first];
        self.describe(time_s, moved, since, now_s)
    }

    fn describe(&mut self, time_s: f64, moved: f64, since: f64, now_s: f64) -> Option<Jump> {
        let volatility = self.volatility(now_s)?;
        let market = self.market.as_mut()?;
        let seconds_left = market.end_s - time_s;
        if !WHEN.contains(&seconds_left) {
            return None;
        }
        let before = up_to(&market.changes, since).checked_sub(1)?;
        let (old_bid, old_ask) = (market.bids[before], market.asks[before]);
        let (bid, ask) = market.best()?;
        if ask - bid > WIDEST_SPREAD + 1e-9 || volatility == 0.0 {
            return None;
        }
        let deviation = average_deviation(volatility, seconds_left);
        if deviation <= 0.0 {
            return None;
        }
        let (side, direction) = if moved > 0.0 {
            (Side::Up, 1.0)
        } else {
            (Side::Down, -1.0)
        };
        // Prices of Up, before the move and now.
        let old_mid = (old_ask + old_bid) / 2.0;
        let mid = (ask + bid) / 2.0;
        let chance = phi_inv(old_mid.clamp(0.005, 0.995)) + moved / deviation;
        let expected = direction * (phi(chance) - old_mid);
        let done = direction * (mid - old_mid);
        let gap = expected - done;
        let price = if side == Side::Up { ask } else { 1.0 - bid };
        if gap < SMALLEST_GAP || !ASKS.contains(&price) {
            return None;
        }

        let look = time_s + LOOK_S;
        let (messages, changes) = (&market.messages, &market.changes);
        let age = |times: &[f64]| {
            up_to(times, look)
                .checked_sub(1)
                .map_or(5.0, |i| look - times[i])
        };
        let count =
            |times: &[f64], from: f64| up_to(times, look) as f64 - up_to(times, from) as f64;
        let volume: f64 = {
            let from = under(&self.futures.times, time_s - WINDOW_S);
            let to = up_to(&self.futures.times, time_s);
            self.futures
                .sizes
                .get(from..to)
                .map_or(0.0, |s| s.iter().sum())
        };
        let spot_move = match (
            self.spot.price_at(time_s),
            self.spot.price_at(time_s - WINDOW_S),
        ) {
            (Some(now), Some(then)) => direction * (now - then),
            _ => f64::NAN,
        };
        let asks = market.asks_of(side);
        let within = |cents: f64| {
            let limit = round_to(price + cents, 2) + 1e-9;
            let levels = asks.iter().filter(|(p, _)| *p <= limit);
            (
                levels.clone().map(|(p, z)| p * z).sum::<f64>(),
                levels.count() as f64,
            )
        };
        let burst = &mut market.bursts[side.index()];
        if burst.last().is_some_and(|(at, _)| time_s - at > 1.0) {
            burst.clear();
        }
        let recent = |age: f64| burst.iter().filter(|(at, _)| time_s - at <= age).count() as f64;
        let (dollars_1, _) = within(0.01);
        let (dollars_3, levels_3) = within(0.03);
        let numbers = [
            gap,
            expected,
            done,
            old_mid,
            mid,
            price,
            ask - bid,
            seconds_left,
            volatility,
            moved.abs(),
            moved.abs() / deviation,
            direction * volume,
            count(changes, look - 0.5),
            count(messages, look - 0.5),
            count(changes, look - 1.0),
            count(changes, look - 5.0),
            count(changes, since),
            count(messages, since),
            age(messages),
            age(changes),
            spot_move,
            direction,
            asks.first().map_or(0.0, |(p, z)| p * z),
            dollars_1,
            dollars_3,
            levels_3,
            recent(0.5),
            recent(2.0),
            burst.first().map_or(0.0, |(at, _)| time_s - at),
            burst.iter().map(|(_, gap)| *gap).fold(0.0, f64::max),
        ];
        burst.push((time_s, gap));
        Some(Jump {
            time_s,
            side,
            seconds_left,
            ask: price,
            numbers: numbers.map(|n| round_to(n, 6)),
            asks: asks.into_iter().map(|(p, z)| (p, round_to(z, 2))).collect(),
        })
    }
}

#[cfg(test)]
mod tests;

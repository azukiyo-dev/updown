//! The limits. `Gate::approve` is the only way to get an `Approved` order, and an
//! exchange sends nothing else.

use std::collections::BTreeMap;
use std::fmt;
use std::path::PathBuf;

use updown_core::rules::TAKER_FEE_RATE;
use updown_core::{Action, Side};

use crate::ledger::{day_of, Holding, Ledger};

/// Sums of dollars are compared with this much slack for rounding.
const SLACK: f64 = 1e-9;

/// Dollars. `None` means no limit, which only a paper run may use.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Limits {
    pub max_order: Option<f64>,
    pub max_market: Option<f64>,
    pub max_day: Option<f64>,
    pub max_loss: Option<f64>,
}

impl Limits {
    pub fn complete(&self) -> bool {
        [self.max_order, self.max_market, self.max_day, self.max_loss]
            .iter()
            .all(|limit| limit.is_some_and(|l| l.is_finite() && l > 0.0))
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// Waits in the book and never takes.
    Rest,
    /// Takes what is there at once, the rest is dropped.
    Take,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Size {
    Shares(f64),
    /// Only for a purchase that takes.
    Dollars(f64),
}

/// An order a strategy wants to send.
#[derive(Clone, Debug, PartialEq)]
pub struct Intent {
    /// Name of the market.
    pub market: String,
    /// When it closes, in seconds since 1970.
    pub ends: i64,
    pub token: String,
    pub side: Side,
    pub action: Action,
    pub kind: Kind,
    /// Limit price.
    pub cents: i64,
    pub size: Size,
}

impl Intent {
    pub fn price(&self) -> f64 {
        self.cents as f64 / 100.0
    }

    /// The most a purchase can cost, fee included. A sale costs nothing.
    pub fn cost(&self) -> f64 {
        if self.action == Action::Sell {
            return 0.0;
        }
        let amount = match self.size {
            Size::Shares(shares) => shares * self.price(),
            Size::Dollars(dollars) => dollars,
        };
        match self.kind {
            Kind::Rest => amount,
            Kind::Take => amount * (1.0 + TAKER_FEE_RATE),
        }
    }

    pub fn shares_sold(&self) -> f64 {
        match (self.action, self.size) {
            (Action::Sell, Size::Shares(shares)) => shares,
            _ => 0.0,
        }
    }
}

/// An order that passed the limits and is counted as spent.
#[derive(Debug)]
pub struct Approved {
    number: u64,
    intent: Intent,
}

impl Approved {
    pub fn number(&self) -> u64 {
        self.number
    }

    pub fn intent(&self) -> &Intent {
        &self.intent
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Refusal {
    Stopped,
    Stale,
    Invalid,
    NotHeld,
    OrderLimit,
    MarketLimit,
    DayLimit,
    LossLimit,
    NotRecorded,
}

impl fmt::Display for Refusal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Refusal::Stopped => "the program is stopping",
            Refusal::Stale => "the data is too old",
            Refusal::Invalid => "the price or the size is not valid",
            Refusal::NotHeld => "more shares than are held",
            Refusal::OrderLimit => "over the limit per order",
            Refusal::MarketLimit => "over the limit per market",
            Refusal::DayLimit => "over the limit per day",
            Refusal::LossLimit => "the loss limit of the day is reached",
            Refusal::NotRecorded => "the spending file cannot be written",
        })
    }
}

/// How fresh the data behind a decision is.
#[derive(Clone, Copy, Debug)]
pub struct Freshness {
    pub book_age_ms: i64,
    /// False while the orders and positions on the exchange are not known.
    pub account: bool,
}

pub struct Gate {
    limits: Limits,
    ledger: Ledger,
    file: Option<PathBuf>,
    max_book_age_ms: i64,
    next: u64,
    /// Money in open purchase orders.
    waiting: f64,
    /// Shares in open sale orders, by token.
    locked: BTreeMap<String, f64>,
    stopped: bool,
    largest_order: f64,
    /// Profit of the days that ended while the program ran.
    earlier: f64,
}

impl Gate {
    /// With a `file`, every change of the ledger is written to it.
    pub fn new(
        limits: Limits,
        ledger: Ledger,
        file: Option<PathBuf>,
        max_book_age_ms: i64,
    ) -> Gate {
        Gate {
            limits,
            ledger,
            file,
            max_book_age_ms,
            next: 0,
            waiting: 0.0,
            locked: BTreeMap::new(),
            stopped: false,
            largest_order: 0.0,
            earlier: 0.0,
        }
    }

    pub fn limits(&self) -> Limits {
        self.limits
    }

    pub fn ledger(&self) -> &Ledger {
        &self.ledger
    }

    pub fn largest_order(&self) -> f64 {
        self.largest_order
    }

    pub fn max_book_age_ms(&self) -> i64 {
        self.max_book_age_ms
    }

    /// Dollars in shares held and in waiting purchases.
    pub fn at_risk(&self) -> f64 {
        let holdings = self
            .ledger
            .markets
            .values()
            .flat_map(|m| m.holdings.values());
        self.waiting + holdings.map(|h| h.cost).sum::<f64>()
    }

    /// Money made or lost, with what is held at its present value. Only the change since
    /// the program started means anything.
    pub fn net(&self) -> f64 {
        self.earlier - self.ledger.loss()
    }

    fn roll(&mut self, now_ms: i64) {
        let day = day_of(now_ms);
        if day != self.ledger.day {
            if !self.ledger.day.is_empty() {
                self.earlier = self.net();
            }
            self.ledger.roll(day, self.waiting);
        }
    }

    /// Nothing is approved afterwards.
    pub fn stop(&mut self) {
        self.stopped = true;
    }

    pub fn over_loss(&self) -> bool {
        self.limits
            .max_loss
            .is_some_and(|max| self.ledger.loss() >= max - SLACK)
    }

    /// Shares of a token that are held and not already in a sale order.
    pub fn free_shares(&self, token: &str) -> f64 {
        self.ledger.held(token) - self.locked.get(token).copied().unwrap_or(0.0)
    }

    /// Every order goes through here just before it is signed. An order that would pass a
    /// limit is refused, never made smaller.
    pub fn approve(
        &mut self,
        intent: Intent,
        fresh: Freshness,
        now_ms: i64,
    ) -> Result<Approved, Refusal> {
        self.roll(now_ms);
        if self.stopped {
            return Err(Refusal::Stopped);
        }
        if self.over_loss() {
            return Err(Refusal::LossLimit);
        }
        if !fresh.account || fresh.book_age_ms > self.max_book_age_ms {
            return Err(Refusal::Stale);
        }
        let amount = match (intent.size, intent.action, intent.kind) {
            (Size::Shares(shares), _, _) => shares,
            (Size::Dollars(dollars), Action::Buy, Kind::Take) => dollars,
            _ => return Err(Refusal::Invalid),
        };
        if !(1..=99).contains(&intent.cents) || !amount.is_finite() || amount <= 0.0 {
            return Err(Refusal::Invalid);
        }
        let cost = intent.cost();
        let shares = intent.shares_sold();
        if intent.action == Action::Sell {
            if shares > self.free_shares(&intent.token) + SLACK {
                return Err(Refusal::NotHeld);
            }
        } else {
            self.check_money(&intent.market, cost)?;
        }

        let before = self.ledger.clone();
        let market = self
            .ledger
            .markets
            .entry(intent.market.clone())
            .or_default();
        market.ends = intent.ends;
        market.spent += cost;
        self.ledger.spent += cost;
        if !self.save() {
            self.ledger = before;
            return Err(Refusal::NotRecorded);
        }
        self.waiting += cost;
        if shares > 0.0 {
            *self.locked.entry(intent.token.clone()).or_default() += shares;
        }
        self.largest_order = self.largest_order.max(cost);
        self.next += 1;
        Ok(Approved {
            number: self.next,
            intent,
        })
    }

    fn check_money(&self, market: &str, cost: f64) -> Result<(), Refusal> {
        let over = |used: f64, max: Option<f64>| max.is_some_and(|max| used + cost > max + SLACK);
        let in_market = self.ledger.markets.get(market).map_or(0.0, |m| m.spent);
        if over(0.0, self.limits.max_order) {
            return Err(Refusal::OrderLimit);
        }
        if over(in_market, self.limits.max_market) {
            return Err(Refusal::MarketLimit);
        }
        if over(self.ledger.spent, self.limits.max_day) {
            return Err(Refusal::DayLimit);
        }
        Ok(())
    }

    /// Writes the ledger. False when it could not be written.
    pub fn save(&self) -> bool {
        match &self.file {
            Some(path) => self.ledger.save(path).is_ok(),
            None => true,
        }
    }

    /// An order ended: what it did not use no longer counts as spent.
    pub fn release(&mut self, market: &str, money: f64, token: &str, shares: f64) {
        self.waiting = (self.waiting - money).max(0.0);
        self.ledger.spent = (self.ledger.spent - money).max(0.0);
        if let Some(m) = self.ledger.markets.get_mut(market) {
            m.spent = (m.spent - money).max(0.0);
        }
        self.unlock(token, shares);
        self.save();
    }

    pub fn unlock(&mut self, token: &str, shares: f64) {
        if let Some(locked) = self.locked.get_mut(token) {
            *locked = (*locked - shares).max(0.0);
        }
    }

    /// Records a purchase. `from_waiting` is the part of the money that was already
    /// counted when the order was approved.
    pub fn bought(
        &mut self,
        intent: &Intent,
        shares: f64,
        money: f64,
        fee: f64,
        from_waiting: f64,
    ) {
        let total = money + fee;
        let extra = total - from_waiting;
        let market = self
            .ledger
            .markets
            .entry(intent.market.clone())
            .or_default();
        market.ends = intent.ends;
        market.paid += total;
        market.spent += extra;
        let holding = market
            .holdings
            .entry(intent.token.clone())
            .or_insert(Holding {
                side: intent.side,
                shares: 0.0,
                cost: 0.0,
                mark: intent.price(),
            });
        holding.shares += shares;
        holding.cost += money;
        if holding.shares <= SLACK {
            market.holdings.remove(&intent.token);
        }
        self.ledger.paid += total;
        self.ledger.spent += extra;
        self.waiting = (self.waiting - from_waiting).max(0.0);
        self.save();
    }

    /// Records a sale. `from_locked` is the part of the shares that was in a sale order.
    pub fn sold(&mut self, intent: &Intent, shares: f64, money: f64, fee: f64, from_locked: f64) {
        let Some(market) = self.ledger.markets.get_mut(&intent.market) else {
            return;
        };
        market.received += money - fee;
        self.ledger.received += money - fee;
        take_shares(&mut market.holdings, &intent.token, shares);
        self.unlock(&intent.token, from_locked);
        self.save();
    }

    /// Pays a closed market and returns its profit. A share of the winner is worth a
    /// dollar; with no winner, what is held counts as lost.
    pub fn settle(&mut self, market: &str, winner: Option<Side>) -> Option<f64> {
        let m = self.ledger.markets.get_mut(market)?;
        if m.holdings.is_empty() {
            return None;
        }
        let payout: f64 = m
            .holdings
            .values()
            .filter(|h| Some(h.side) == winner)
            .map(|h| h.shares)
            .sum();
        m.holdings.clear();
        m.received += payout;
        self.ledger.received += payout;
        let profit = m.received - m.paid;
        self.save();
        Some(profit)
    }

    /// Turns dollars into pairs of one Up and one Down share, within the limits.
    /// `up` and `down` describe the two purchases of `pairs` shares at 50 cents.
    pub fn split(&mut self, up: &Intent, down: &Intent, pairs: f64) -> Result<(), Refusal> {
        if self.stopped {
            return Err(Refusal::Stopped);
        }
        self.check_money(&up.market, pairs)?;
        self.bought(up, pairs, pairs * up.price(), 0.0, 0.0);
        self.bought(down, pairs, pairs * down.price(), 0.0, 0.0);
        Ok(())
    }

    /// Counts a split with real money before it is asked for, like an order.
    pub fn begin_split(
        &mut self,
        market: &str,
        ends: i64,
        dollars: f64,
        now_ms: i64,
    ) -> Result<(), Refusal> {
        self.roll(now_ms);
        if self.stopped {
            return Err(Refusal::Stopped);
        }
        if self.over_loss() {
            return Err(Refusal::LossLimit);
        }
        self.check_money(market, dollars)?;
        let before = self.ledger.clone();
        let entry = self.ledger.markets.entry(market.to_string()).or_default();
        entry.ends = ends;
        entry.spent += dollars;
        entry.split += dollars;
        self.ledger.spent += dollars;
        if !self.save() {
            self.ledger = before;
            return Err(Refusal::NotRecorded);
        }
        self.waiting += dollars;
        self.largest_order = self.largest_order.max(dollars);
        Ok(())
    }

    /// A split that did not happen counts nothing.
    pub fn split_refused(&mut self, market: &str, dollars: f64) {
        if let Some(m) = self.ledger.markets.get_mut(market) {
            m.split = (m.split - dollars).max(0.0);
        }
        self.release(market, dollars, "", 0.0);
    }

    /// Records a split that happened, or may have. `asked` dollars were counted before it
    /// left and stay spent, except what `done` left out. `up` and `down` are the shares the
    /// account shows, at 50 cents each.
    pub fn split_counted(&mut self, up: &Intent, down: &Intent, asked: f64, done: f64) {
        let shares = [up, down].map(|intent| match intent.size {
            Size::Shares(shares) => shares,
            Size::Dollars(_) => 0.0,
        });
        let paid = [shares[0] * up.price(), shares[1] * down.price()];
        let unused = (asked - done).max(0.0);
        self.release(&up.market, unused, "", 0.0);
        // What was paid for no share the account shows is not waiting any more.
        self.waiting = (self.waiting - (done - paid[0] - paid[1])).max(0.0);
        for (i, intent) in [up, down].into_iter().enumerate() {
            self.bought(intent, shares[i], paid[i], 0.0, paid[i]);
        }
    }

    /// Keeps shares out of the sale orders while they are being merged.
    pub fn lock(&mut self, token: &str, shares: f64) {
        *self.locked.entry(token.to_string()).or_default() += shares;
    }

    /// Turns pairs of Up and Down shares back into dollars. Returns the pairs merged.
    pub fn merge(&mut self, market: &str, pairs: f64) -> f64 {
        let Some(m) = self.ledger.markets.get_mut(market) else {
            return 0.0;
        };
        let held = |side| {
            m.holdings
                .iter()
                .find(|(_, h)| h.side == side)
                .map(|(token, h)| (token.clone(), h.shares))
        };
        let (Some(up), Some(down)) = (held(Side::Up), held(Side::Down)) else {
            return 0.0;
        };
        let free = |(token, shares): &(String, f64)| {
            shares - self.locked.get(token).copied().unwrap_or(0.0)
        };
        let pairs = pairs.min(free(&up)).min(free(&down)).max(0.0);
        take_shares(&mut m.holdings, &up.0, pairs);
        take_shares(&mut m.holdings, &down.0, pairs);
        m.received += pairs;
        self.ledger.received += pairs;
        self.save();
        pairs
    }

    /// The price a buyer offers now, used to count the loss.
    pub fn mark(&mut self, token: &str, price: f64) {
        for market in self.ledger.markets.values_mut() {
            if let Some(holding) = market.holdings.get_mut(token) {
                holding.mark = price;
            }
        }
    }

    /// Takes the number of shares the exchange reports. Shares that the ledger did not
    /// know about are counted at `price`, so that they are neither a gain nor a loss, and
    /// at a dollar each against the limit of the market.
    pub fn adopt(&mut self, intent: &Intent, shares: f64, price: f64) {
        let held = self.ledger.held(&intent.token);
        if shares > held + SLACK {
            let found = shares - held;
            let worth = found * price;
            self.bought(intent, found, worth, 0.0, 0.0);
            let extra = found - worth;
            if let Some(m) = self.ledger.markets.get_mut(&intent.market) {
                m.spent += extra;
            }
        } else if let Some(m) = self.ledger.markets.get_mut(&intent.market) {
            take_shares(&mut m.holdings, &intent.token, held - shares);
        }
        self.save();
    }

    /// Saves the day and forgets old markets.
    pub fn tick(&mut self, now_ms: i64) {
        self.roll(now_ms);
        self.ledger.prune(now_ms / 1000);
    }
}

fn take_shares(holdings: &mut BTreeMap<String, Holding>, token: &str, shares: f64) {
    let Some(holding) = holdings.get_mut(token) else {
        return;
    };
    let left = (holding.shares - shares).max(0.0);
    if left <= 1e-6 {
        holdings.remove(token);
    } else {
        holding.cost *= left / holding.shares;
        holding.shares = left;
    }
}

#[cfg(test)]
mod tests;

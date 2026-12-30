//! The orders of the program: what was sent, what was traded and what is still unknown.
//! Nothing here talks to the network.

use std::collections::{BTreeMap, HashMap, HashSet};

use updown_core::rules::taker_fee;
use updown_core::runfiles::{round, Event, EventKind};
use updown_core::{Action, Side};

use crate::exchange::{Account, Cancelled, Execution, Placed};
use crate::gate::{Approved, Freshness, Gate, Intent, Kind, Refusal};

/// An order with no answer is looked for on the exchange for this long.
pub const UNKNOWN_WAIT_MS: i64 = 10_000;
/// A new order may not be listed yet for this long.
const LISTING_MS: i64 = 3_000;
/// An order whose answer never came at all becomes unknown.
const SENDING_WAIT_MS: i64 = 60_000;
/// Wait before asking again after a failed cancellation or a refused order.
const RETRY_MS: i64 = 1_000;
/// Ended orders are kept this long, so that late trades find them.
const KEPT_MS: i64 = 900_000;
const EARLY_KEPT: usize = 500;
const NONE: f64 = 1e-9;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State {
    Sending,
    Live,
    Cancelling,
    Unknown,
    Done,
}

/// Shares and dollars.
type Amount = (f64, f64);

#[derive(Clone, Debug)]
pub struct Order {
    pub number: u64,
    pub id: Option<String>,
    pub intent: Intent,
    pub state: State,
    pub sent_ms: i64,
    /// Money and shares still set aside for this order.
    money: f64,
    shares: f64,
    /// Traded according to the answers about the order itself.
    answer: Amount,
    /// Traded according to each trade, by trade id.
    trades: BTreeMap<String, Amount>,
    /// Trades that did not go through.
    failed: Amount,
    /// What the ledger has recorded.
    filled: Amount,
    retry_ms: i64,
}

impl Order {
    pub fn filled_shares(&self) -> f64 {
        self.filled.0
    }
}

/// What a sync asks the caller to cancel.
#[derive(Debug, Default, PartialEq)]
pub struct Leftovers {
    /// Orders on the exchange that this program does not know.
    pub strays: Vec<String>,
    /// Tokens where an order was given up without being found.
    pub tokens: Vec<String>,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Counts {
    pub trades: u64,
    pub won: u64,
    pub lost: u64,
    pub fees: f64,
}

pub struct Desk {
    pub gate: Gate,
    orders: Vec<Order>,
    failed_trades: HashSet<(String, String)>,
    /// Trades of orders whose id is not known yet.
    early: Vec<Execution>,
    events: Vec<Event>,
    /// Refusals already written for a market, so that each is written once.
    told: HashSet<(String, Refusal)>,
    /// When a token may get a new order after a refusal.
    refused: HashMap<(String, Action), i64>,
    pub counts: Counts,
}

impl Desk {
    pub fn new(gate: Gate) -> Desk {
        Desk {
            gate,
            orders: Vec::new(),
            failed_trades: HashSet::new(),
            early: Vec::new(),
            events: Vec::new(),
            told: HashSet::new(),
            refused: HashMap::new(),
            counts: Counts::default(),
        }
    }

    /// Asks the gate. Returns the order to send, or `None` when it was refused.
    pub fn submit(&mut self, intent: Intent, fresh: Freshness, now_ms: i64) -> Option<Approved> {
        let approved = match self.gate.approve(intent.clone(), fresh, now_ms) {
            Ok(approved) => approved,
            Err(refusal) => {
                if refusal != Refusal::Stale && self.told.insert((intent.market.clone(), refusal)) {
                    self.log(&intent, EventKind::Refused, now_ms, refusal.to_string());
                }
                return None;
            }
        };
        self.event(&intent, EventKind::Order, now_ms, |_| {});
        self.orders.push(Order {
            number: approved.number(),
            id: None,
            money: intent.cost(),
            shares: intent.shares_sold(),
            intent,
            state: State::Sending,
            sent_ms: now_ms,
            answer: (0.0, 0.0),
            trades: BTreeMap::new(),
            failed: (0.0, 0.0),
            filled: (0.0, 0.0),
            retry_ms: 0,
        });
        Some(approved)
    }

    pub fn orders(&self) -> impl Iterator<Item = &Order> {
        self.orders.iter().filter(|o| o.state != State::Done)
    }

    /// The order on this token and direction that is not over, if any.
    pub fn working(&self, token: &str, action: Action) -> Option<&Order> {
        self.orders()
            .find(|o| o.intent.token == token && o.intent.action == action)
    }

    /// True shortly after a refusal, so that the same order is not sent in a loop.
    pub fn cooling(&self, token: &str, action: Action, now_ms: i64) -> bool {
        self.refused
            .get(&(token.to_string(), action))
            .is_some_and(|until| now_ms < *until)
    }

    /// The exchange ids of the orders that may still wait.
    pub fn ids(&self) -> Vec<String> {
        self.orders().filter_map(|o| o.id.clone()).collect()
    }

    pub fn placed(&mut self, number: u64, placed: Placed, now_ms: i64) {
        let Some(at) = self.orders.iter().position(|o| o.number == number) else {
            return;
        };
        let intent = self.orders[at].intent.clone();
        match placed {
            Placed::Accepted { id, shares, money } => {
                let order = &mut self.orders[at];
                order.id = Some(id.clone());
                order.answer = larger(order.answer, (shares, money));
                if order.state != State::Done {
                    order.state = State::Live;
                }
                self.take_early(at, &id);
                self.apply(at, now_ms);
                if intent.kind == Kind::Take {
                    self.finish(at);
                }
            }
            Placed::Refused(reason) => {
                self.finish(at);
                self.refused
                    .insert((intent.token.clone(), intent.action), now_ms + RETRY_MS);
                self.log(&intent, EventKind::Refused, now_ms, reason);
            }
            Placed::Unknown(reason) => {
                if self.orders[at].state == State::Sending {
                    self.orders[at].state = State::Unknown;
                }
                let text = format!("no answer for an order, it counts as sent: {reason}");
                self.log(&intent, EventKind::Note, now_ms, text);
            }
        }
    }

    /// Marks the waiting orders that `pick` chooses as being cancelled. Returns their ids.
    pub fn cancel(&mut self, now_ms: i64, pick: impl Fn(&Intent) -> bool) -> Vec<String> {
        let mut ids = Vec::new();
        for order in &mut self.orders {
            if order.state != State::Live || now_ms < order.retry_ms || !pick(&order.intent) {
                continue;
            }
            if let Some(id) = &order.id {
                order.state = State::Cancelling;
                ids.push(id.clone());
            }
        }
        ids
    }

    /// An order is over only when the exchange says it cancelled it.
    pub fn cancelled(&mut self, asked: &[String], answer: Result<Cancelled, String>, now_ms: i64) {
        let done = answer.map(|a| a.done).unwrap_or_default();
        for id in asked {
            let Some(at) = self.find(id) else { continue };
            if done.contains(id) {
                self.end_cancelled(at, now_ms);
            } else if self.orders[at].state == State::Cancelling {
                self.orders[at].state = State::Live;
                self.orders[at].retry_ms = now_ms + RETRY_MS;
            }
        }
    }

    /// The exchange dropped an order by itself.
    pub fn gone(&mut self, id: &str, now_ms: i64) {
        if let Some(at) = self.find(id) {
            self.end_cancelled(at, now_ms);
        }
    }

    pub fn execution(&mut self, execution: Execution, now_ms: i64) {
        let key = (execution.trade.clone(), execution.order.clone());
        if self.failed_trades.contains(&key) {
            return;
        }
        if execution.failed {
            self.failed_trades.insert(key);
        }
        let Some(at) = self.find(&execution.order) else {
            self.early
                .retain(|e| (e.trade != execution.trade) || (e.order != execution.order));
            if !execution.failed {
                self.early.push(execution);
            }
            if self.early.len() > EARLY_KEPT {
                self.early.remove(0);
            }
            return;
        };
        let amount = (execution.shares, execution.shares * execution.price);
        let order = &mut self.orders[at];
        if execution.failed {
            order.trades.remove(&execution.trade);
            order.failed = (order.failed.0 + amount.0, order.failed.1 + amount.1);
        } else {
            order.trades.insert(execution.trade, amount);
        }
        self.apply(at, now_ms);
    }

    /// Takes what the exchange says about our orders, asked at `asked_ms`.
    pub fn synced(&mut self, asked_ms: i64, account: Account, now_ms: i64) -> Leftovers {
        let mut leftovers = Leftovers::default();
        for execution in account.executions {
            self.execution(execution, now_ms);
        }
        for open in account.open {
            let matched = (open.matched, open.matched * open.cents as f64 / 100.0);
            let at = self.find(&open.id).or_else(|| {
                let at = self.orders.iter().position(|o| {
                    o.id.is_none()
                        && o.state != State::Done
                        && o.intent.token == open.token
                        && o.intent.action == open.action
                        && o.intent.cents == open.cents
                })?;
                if self.orders[at].state == State::Unknown {
                    self.orders[at].id = Some(open.id.clone());
                    self.take_early(at, &open.id);
                }
                Some(at)
            });
            let Some(at) = at else {
                leftovers.strays.push(open.id);
                continue;
            };
            let order = &mut self.orders[at];
            if order.id.is_none() {
                // Still being sent: its own answer will come.
                continue;
            }
            order.answer = larger(order.answer, matched);
            match order.state {
                State::Unknown => order.state = State::Live,
                // Believed over, yet still waiting: its money is no longer set aside.
                State::Done => leftovers.strays.push(open.id),
                _ => {}
            }
            self.apply(at, now_ms);
        }
        for (id, matched) in account.closed {
            let Some(at) = self.find(&id) else { continue };
            let order = &mut self.orders[at];
            // An order sent just before the question may not have been listed yet.
            if order.state == State::Done || order.sent_ms + LISTING_MS > asked_ms {
                continue;
            }
            order.answer = larger(order.answer, (matched, matched * order.intent.price()));
            self.apply(at, now_ms);
            self.finish(at);
        }
        for at in 0..self.orders.len() {
            if self.orders[at].state == State::Unknown && self.orders[at].id.is_none() {
                self.look_for(at, asked_ms, now_ms, &mut leftovers);
            }
        }
        leftovers
    }

    /// Looks for an order with no answer among the trades. Gives it up when the exchange
    /// still shows nothing of it well after it was sent.
    fn look_for(&mut self, at: usize, asked_ms: i64, now_ms: i64, leftovers: &mut Leftovers) {
        let order = &self.orders[at];
        let intent = order.intent.clone();
        let sent_ms = order.sent_ms;
        let found = self.early.iter().find(|e| {
            let within = match intent.action {
                Action::Buy => e.price <= intent.price() + NONE,
                Action::Sell => e.price >= intent.price() - NONE,
            };
            e.token == intent.token
                && e.action == intent.action
                && within
                && e.time_ms >= sent_ms - 2_000
        });
        if let Some(id) = found.map(|e| e.order.clone()) {
            self.orders[at].id = Some(id.clone());
            self.orders[at].state = State::Live;
            self.take_early(at, &id);
            self.apply(at, now_ms);
            if intent.kind == Kind::Take {
                self.finish(at);
            }
        } else if asked_ms - sent_ms >= UNKNOWN_WAIT_MS {
            self.finish(at);
            if intent.kind == Kind::Rest {
                leftovers.tokens.push(intent.token.clone());
            }
            let text = "the exchange shows nothing of an order that got no answer".to_string();
            self.log(&intent, EventKind::Note, now_ms, text);
        }
    }

    /// Orders that have waited for an answer far too long become unknown.
    pub fn expire(&mut self, now_ms: i64) {
        for order in &mut self.orders {
            if order.state == State::Sending && now_ms - order.sent_ms > SENDING_WAIT_MS {
                order.state = State::Unknown;
            }
        }
        self.orders
            .retain(|o| o.state != State::Done || now_ms - o.sent_ms < KEPT_MS);
    }

    pub fn settle(&mut self, market: &str, winner: Option<Side>, now_ms: i64) {
        let Some(profit) = self.gate.settle(market, winner) else {
            return;
        };
        if profit >= 0.0 {
            self.counts.won += 1;
        } else {
            self.counts.lost += 1;
        }
        let mut event = Event::new(now_ms, EventKind::Settled);
        event.market = Some(market.to_string());
        event.side = winner;
        event.profit = Some(round(profit));
        if winner.is_none() {
            event = event.text("no result was found: what was held counts as lost");
        }
        self.events.push(event);
    }

    pub fn note(&mut self, now_ms: i64, kind: EventKind, text: impl Into<String>) {
        self.events.push(Event::new(now_ms, kind).text(text));
    }

    pub fn take_events(&mut self) -> Vec<Event> {
        std::mem::take(&mut self.events)
    }

    fn find(&self, id: &str) -> Option<usize> {
        self.orders.iter().position(|o| o.id.as_deref() == Some(id))
    }

    fn take_early(&mut self, at: usize, id: &str) {
        let trades = &mut self.orders[at].trades;
        self.early.retain(|e| {
            if e.order != id {
                return true;
            }
            trades.insert(e.trade.clone(), (e.shares, e.shares * e.price));
            false
        });
    }

    /// Records in the ledger what was traded since the last time. The answers and the
    /// trades tell about the same shares, so the larger of the two is taken.
    fn apply(&mut self, at: usize, now_ms: i64) {
        let order = &mut self.orders[at];
        let traded = order
            .trades
            .values()
            .fold((0.0, 0.0), |sum, t| (sum.0 + t.0, sum.1 + t.1));
        let answered = (
            order.answer.0 - order.failed.0,
            order.answer.1 - order.failed.1,
        );
        let total = larger(traded, answered);
        let (shares, money) = (total.0 - order.filled.0, total.1 - order.filled.1);
        if shares.abs() <= NONE {
            return;
        }
        order.filled = total;
        let intent = order.intent.clone();
        if shares < 0.0 {
            match intent.action {
                Action::Buy => self.gate.sold(&intent, -shares, -money, 0.0, 0.0),
                Action::Sell => self.gate.bought(&intent, -shares, -money, 0.0, 0.0),
            }
            let text = "a trade did not go through".to_string();
            self.log(&intent, EventKind::Note, now_ms, text);
            return;
        }
        let price = money / shares;
        let fee = match intent.kind {
            Kind::Rest => 0.0,
            Kind::Take => taker_fee(price, shares),
        };
        match intent.action {
            Action::Buy => {
                let used = order.money.min(money + fee);
                order.money -= used;
                self.gate.bought(&intent, shares, money, fee, used);
            }
            Action::Sell => {
                let used = order.shares.min(shares);
                order.shares -= used;
                self.gate.sold(&intent, shares, money, fee, used);
            }
        }
        let complete = intent.kind == Kind::Rest
            && matches!(intent.size, crate::gate::Size::Shares(s) if total.0 >= s - 1e-6);
        let delay = now_ms - order.sent_ms;
        self.counts.trades += 1;
        self.counts.fees += fee;
        self.event(&intent, EventKind::Fill, now_ms, |event| {
            event.price = Some(round(price));
            event.shares = Some(round(shares));
            event.fee = Some(round(fee));
            event.delay = Some(delay);
        });
        if complete {
            self.finish(at);
        }
    }

    fn end_cancelled(&mut self, at: usize, now_ms: i64) {
        if self.orders[at].state == State::Done {
            return;
        }
        let intent = self.orders[at].intent.clone();
        self.finish(at);
        self.event(&intent, EventKind::Cancel, now_ms, |_| {});
    }

    /// The order is over: what it did not use is given back.
    fn finish(&mut self, at: usize) {
        let order = &mut self.orders[at];
        order.state = State::Done;
        let (money, shares) = (order.money, order.shares);
        order.money = 0.0;
        order.shares = 0.0;
        let intent = order.intent.clone();
        self.gate
            .release(&intent.market, money, &intent.token, shares);
    }

    fn log(&mut self, intent: &Intent, kind: EventKind, now_ms: i64, text: String) {
        self.event(intent, kind, now_ms, |event| event.text = Some(text));
    }

    fn event(
        &mut self,
        intent: &Intent,
        kind: EventKind,
        now_ms: i64,
        fill: impl FnOnce(&mut Event),
    ) {
        let mut event = Event::new(now_ms, kind);
        event.market = Some(intent.market.clone());
        event.side = Some(intent.side);
        event.action = Some(intent.action);
        event.price = Some(intent.price());
        if let crate::gate::Size::Shares(shares) = intent.size {
            event.shares = Some(round(shares));
        }
        fill(&mut event);
        self.events.push(event);
    }
}

fn larger(a: Amount, b: Amount) -> Amount {
    if b.0 > a.0 + NONE {
        b
    } else {
        a
    }
}

#[cfg(test)]
mod tests;

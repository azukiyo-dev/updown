//! Turns what a strategy wants into orders, and keeps track of them. It does not wait for
//! the exchange: requests run on their own and their answers come back as `Reply`.

use std::collections::{BTreeMap, HashMap};
use std::future::Future;
use std::panic::AssertUnwindSafe;
use std::sync::Arc;

use futures_util::FutureExt;
use tokio::sync::mpsc::{unbounded_channel, UnboundedReceiver, UnboundedSender};
use updown_core::book::{to_cents, Book};
use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::runfiles::EventKind;
use updown_core::{Action, Side};

use crate::desk::Desk;
use crate::exchange::{Account, Cancelled, Exchange, News, Placed};
use crate::gate::{Freshness, Gate, Intent, Kind, Size};
use crate::strategy::{Input, Strategy, View, Wish};
use pairing::{Changed, Pairing};

mod pairing;
mod state;
mod stop;

/// The account is too old for a new order when the exchange has not answered for this long.
const ACCOUNT_AGE_MS: i64 = 15_000;
/// Trades are asked for this far back.
const TRADES_BACK_MS: i64 = 900_000;
const RESULTS_EVERY_MS: i64 = 10_000;
/// A market with no result this long after it closed counts as lost.
const RESULT_WAIT_S: i64 = 3_600;

pub const LOSS_REASON: &str = "the loss limit of the day was reached";

pub struct Config {
    /// No real order is sent.
    pub paper: bool,
    /// How often the exchange is asked about our orders. `None` for a simulation.
    pub sync_every_ms: Option<i64>,
}

/// The answer to a request.
pub enum Reply {
    Placed(u64, Placed),
    Cancelled(Vec<String>, Result<Cancelled, String>),
    TokenCancelled(Result<(), String>),
    Account(i64, Result<Account, String>),
    Changed(Changed),
}

pub struct Engine<S: Strategy, X: Exchange> {
    pub strategy: S,
    pub desk: Desk,
    exchange: Arc<X>,
    config: Config,
    replies: UnboundedSender<Reply>,
    /// Requests that have not answered.
    in_flight: usize,
    market: Option<Market>,
    books: [Book; 2],
    /// Splits and merges with real money.
    pairing: Pairing,
    /// Orders to send once the order they replace is gone, by side then direction.
    pending: [[Option<(i64, f64)>; 2]; 2],
    /// Age of each feed: when it last spoke.
    seen: BTreeMap<String, i64>,
    /// Every token traded by this run.
    tokens: Vec<String>,
    /// Shares found in the wallet, recorded once a price is known.
    found: HashMap<String, f64>,
    account_ms: i64,
    next_sync_ms: i64,
    syncing: bool,
    next_results_ms: i64,
    /// Closed markets whose result is wanted.
    lookups: Vec<String>,
    halted: Option<&'static str>,
    started_ms: i64,
    start_net: f64,
    curve: Vec<(i64, f64)>,
    last_error_ms: i64,
}

impl<S: Strategy, X: Exchange> Engine<S, X> {
    pub fn new(
        strategy: S,
        exchange: Arc<X>,
        gate: Gate,
        config: Config,
        now_ms: i64,
    ) -> (Self, UnboundedReceiver<Reply>) {
        let (replies, received) = unbounded_channel();
        let start_net = gate.net();
        let engine = Engine {
            strategy,
            desk: Desk::new(gate),
            exchange,
            config,
            replies,
            in_flight: 0,
            market: None,
            books: Default::default(),
            pairing: Pairing::default(),
            pending: Default::default(),
            seen: BTreeMap::new(),
            tokens: Vec::new(),
            found: HashMap::new(),
            account_ms: 0,
            next_sync_ms: 0,
            syncing: false,
            next_results_ms: 0,
            lookups: Vec::new(),
            halted: None,
            started_ms: now_ms,
            start_net,
            curve: Vec::new(),
            last_error_ms: 0,
        };
        (engine, received)
    }

    /// Why the program must stop, if it must.
    pub fn halted(&self) -> Option<&'static str> {
        self.halted
    }

    pub fn in_flight(&self) -> usize {
        self.in_flight
    }

    /// Shares the wallet holds on a token, read when the program starts.
    pub fn found(&mut self, token: String, shares: f64) {
        self.found.insert(token, shares);
    }

    /// Closed markets whose result should be looked up.
    pub fn take_lookups(&mut self) -> Vec<String> {
        std::mem::take(&mut self.lookups)
    }

    pub fn handle(&mut self, input: Input<S::Extra>, now_ms: i64) {
        match &input {
            Input::Market(market) => self.switch(market.clone(), now_ms),
            Input::Book(message) => self.book(message, now_ms),
            Input::Oracle(_) => self.heard("oracle", now_ms),
            Input::Binance(_) => self.heard("binance", now_ms),
            Input::Extra(extra) => {
                if let Some(feed) = self.strategy.feed_of(extra) {
                    self.heard(feed, now_ms);
                }
            }
            Input::News(news) => self.news(news.clone(), now_ms),
            Input::Winner { slug, side } => self.desk.settle(slug, Some(*side), now_ms),
            Input::Tick => self.tick(now_ms),
        }
        if self.halted.is_some() {
            return;
        }
        let can_merge = self
            .market
            .as_ref()
            .is_some_and(|m| self.can_merge(&m.slug, now_ms));
        let view = self.market.as_ref().map(|market| {
            let held = Side::BOTH.map(|side| {
                self.desk
                    .gate
                    .ledger()
                    .markets
                    .get(&market.slug)
                    .and_then(|m| m.holdings.get(market.token(side)))
                    .map_or((0.0, 0.0), |h| (h.shares, h.cost))
            });
            let buying = Side::BOTH.map(|side| {
                let token = market.token(side);
                self.desk.working(token, Action::Buy).is_some()
                    || self.desk.cooling(token, Action::Buy, now_ms)
            });
            View {
                now_ms,
                market,
                books: &self.books,
                held,
                buying,
                at_risk: self.desk.gate.at_risk(),
                can_merge,
            }
        });
        let mut wishes = Vec::new();
        self.strategy
            .on_input(&input, view.as_ref(), now_ms, &mut wishes);
        for wish in wishes {
            self.act(wish, now_ms);
        }
    }

    pub fn heard(&mut self, feed: &str, now_ms: i64) {
        self.seen.insert(feed.to_string(), now_ms);
    }

    pub fn reply(&mut self, reply: Reply, now_ms: i64) {
        self.in_flight = self.in_flight.saturating_sub(1);
        match reply {
            Reply::Placed(number, placed) => self.desk.placed(number, placed, now_ms),
            Reply::Cancelled(ids, answer) => {
                if let Err(e) = &answer {
                    self.error(now_ms, format!("a cancellation failed: {e}"));
                }
                self.desk.cancelled(&ids, answer, now_ms);
            }
            Reply::TokenCancelled(answer) => {
                if let Err(e) = answer {
                    self.error(now_ms, format!("a cancellation failed: {e}"));
                }
            }
            Reply::Account(asked_ms, answer) => {
                self.syncing = false;
                self.account(asked_ms, answer, now_ms);
            }
            Reply::Changed(changed) => self.changed(changed, now_ms),
        }
        self.send_pending(now_ms);
    }

    fn account(&mut self, asked_ms: i64, answer: Result<Account, String>, now_ms: i64) {
        let account = match answer {
            Ok(account) => account,
            Err(e) => return self.error(now_ms, format!("the account cannot be read: {e}")),
        };
        let leftovers = self.desk.synced(asked_ms, account, now_ms);
        self.account_ms = asked_ms;
        // A program that never leaves orders waiting must not cancel those of another.
        if self.strategy.rests() {
            self.send_cancel(leftovers.strays);
            for token in leftovers.tokens {
                self.cancel_token(token);
            }
        }
    }

    fn error(&mut self, now_ms: i64, text: String) {
        if now_ms - self.last_error_ms >= 10_000 {
            self.last_error_ms = now_ms;
            eprintln!("{text}");
            self.desk.note(now_ms, EventKind::Note, text);
        }
    }

    fn side_of(&self, token: &str) -> Option<Side> {
        self.market.as_ref()?.side_of(token)
    }

    fn switch(&mut self, market: Market, now_ms: i64) {
        self.pending = Default::default();
        self.books = Default::default();
        let slug = market.slug.clone();
        self.cancel_where(now_ms, |order| order.market != slug);
        self.tokens
            .extend([market.up_token.clone(), market.down_token.clone()]);
        self.exchange.prepare(&market);
        self.market = Some(market);
    }

    fn book(&mut self, message: &ClobMessage, now_ms: i64) {
        let news = self.exchange.market_data(message, now_ms);
        match message {
            ClobMessage::Snapshot { token, bids, asks } => {
                if let Some(side) = self.side_of(token) {
                    self.heard("book", now_ms);
                    self.books[side.index()].snapshot(bids, asks, now_ms);
                    self.record_found(side);
                }
            }
            ClobMessage::Change {
                token,
                side: book_side,
                price,
                shares,
            } => {
                if let Some(side) = self.side_of(token) {
                    self.heard("book", now_ms);
                    self.books[side.index()].change(*book_side, *price, *shares, now_ms);
                }
            }
            ClobMessage::Trade { .. } => {}
            ClobMessage::Lost => {
                self.books = Default::default();
                self.pull_all(now_ms);
            }
        }
        for item in news {
            self.news(item, now_ms);
        }
    }

    /// Records the shares found in the wallet at the price a buyer offers now.
    fn record_found(&mut self, side: Side) {
        let Some(market) = &self.market else { return };
        let token = market.token(side).to_string();
        let Some(shares) = self.found.remove(&token) else {
            return;
        };
        let price = self.books[side.index()].best_bid().map_or(0.0, |b| b.0);
        let intent = Intent {
            market: market.slug.clone(),
            ends: market.end(),
            token,
            side,
            action: Action::Buy,
            kind: Kind::Take,
            cents: to_cents(price),
            size: Size::Shares(shares),
        };
        self.desk.gate.adopt(&intent, shares, price);
    }

    fn news(&mut self, news: News, now_ms: i64) {
        match news {
            News::Execution(execution) => {
                // What was wanted before the trade may not be wanted after it.
                self.pending = Default::default();
                self.desk.execution(execution, now_ms);
            }
            News::Gone(id) => self.desk.gone(&id, now_ms),
            News::Lost => {
                self.account_ms = 0;
                self.next_sync_ms = 0;
                self.pull_all(now_ms);
            }
        }
    }

    fn book_age(&self, side: Side, now_ms: i64) -> i64 {
        let book = &self.books[side.index()];
        if book.is_ready() {
            now_ms - book.updated_ms
        } else {
            i64::MAX
        }
    }

    fn account_known(&self, now_ms: i64) -> bool {
        self.config.sync_every_ms.is_none() || now_ms - self.account_ms <= ACCOUNT_AGE_MS
    }

    fn data_is_old(&self, now_ms: i64) -> bool {
        let age = self
            .book_age(Side::Up, now_ms)
            .min(self.book_age(Side::Down, now_ms));
        age > self.desk.gate.max_book_age_ms() || !self.account_known(now_ms)
    }

    fn intent(
        &self,
        side: Side,
        action: Action,
        kind: Kind,
        cents: i64,
        size: Size,
    ) -> Option<Intent> {
        let market = self.market.as_ref()?;
        Some(Intent {
            market: market.slug.clone(),
            ends: market.end(),
            token: market.token(side).to_string(),
            side,
            action,
            kind,
            cents,
            size,
        })
    }

    fn act(&mut self, wish: Wish, now_ms: i64) {
        match wish {
            Wish::Rest {
                side,
                action,
                order,
            } => self.rest(side, action, order, now_ms),
            Wish::Take {
                side,
                action,
                cents,
                size,
            } => {
                if let Some(intent) = self.intent(side, action, Kind::Take, cents, size) {
                    let busy = self.desk.working(&intent.token, action).is_some();
                    if !busy && !self.desk.cooling(&intent.token, action, now_ms) {
                        self.send(intent, now_ms);
                    }
                }
            }
            Wish::PullAll => self.pull_all(now_ms),
            Wish::Merge { at_least } => self.merge(at_least, now_ms),
            Wish::Split { pairs } => self.split(pairs, now_ms),
        }
    }

    /// Brings the waiting order of one side and direction towards what is wanted. There
    /// is never more than one: the old one must be gone before the new one is sent.
    fn rest(&mut self, side: Side, action: Action, wanted: Option<(i64, f64)>, now_ms: i64) {
        let Some(market) = &self.market else { return };
        let token = market.token(side).to_string();
        let slot = side.index();
        self.pending[slot][action as usize] = None;
        let working = self
            .desk
            .working(&token, action)
            .map(|o| (o.intent.cents, o.intent.size));
        match (working, wanted) {
            (None, Some((cents, shares))) => {
                if self.desk.cooling(&token, action, now_ms) {
                    return;
                }
                let size = Size::Shares(shares);
                if let Some(intent) = self.intent(side, action, Kind::Rest, cents, size) {
                    self.send(intent, now_ms);
                }
            }
            (Some((cents, size)), Some((new_cents, new_shares)))
                if cents == new_cents && size == Size::Shares(new_shares) => {}
            (Some(_), _) => {
                self.pending[slot][action as usize] = wanted;
                self.cancel_where(now_ms, |o| o.token == token && o.action == action);
            }
            (None, None) => {}
        }
    }

    fn send_pending(&mut self, now_ms: i64) {
        if self.halted.is_some() {
            return;
        }
        for side in Side::BOTH {
            for action in [Action::Buy, Action::Sell] {
                if let Some(wanted) = self.pending[side.index()][action as usize] {
                    self.rest(side, action, Some(wanted), now_ms);
                }
            }
        }
    }

    /// The one place where orders leave. The gate is asked just before.
    fn send(&mut self, intent: Intent, now_ms: i64) {
        let fresh = Freshness {
            book_age_ms: self.book_age(intent.side, now_ms),
            account: self.account_known(now_ms),
        };
        let Some(order) = self.desk.submit(intent, fresh, now_ms) else {
            return;
        };
        let (exchange, number) = (self.exchange.clone(), order.number());
        self.request(
            async move { Reply::Placed(number, exchange.place(order).await) },
            Reply::Placed(number, Placed::Unknown("internal error".into())),
        );
    }

    /// Runs a request on its own. Its answer always comes back, even if it panics.
    fn request(&mut self, work: impl Future<Output = Reply> + Send + 'static, if_panic: Reply) {
        self.in_flight += 1;
        let replies = self.replies.clone();
        tokio::spawn(async move {
            let reply = AssertUnwindSafe(work).catch_unwind().await;
            let _ = replies.send(reply.unwrap_or(if_panic));
        });
    }

    fn send_cancel(&mut self, ids: Vec<String>) {
        if ids.is_empty() {
            return;
        }
        let (exchange, asked) = (self.exchange.clone(), ids.clone());
        let failed = Reply::Cancelled(ids.clone(), Err("internal error".into()));
        self.request(
            async move { Reply::Cancelled(asked, exchange.cancel(ids).await) },
            failed,
        );
    }

    fn cancel_where(&mut self, now_ms: i64, pick: impl Fn(&Intent) -> bool) {
        let ids = self.desk.cancel(now_ms, pick);
        self.send_cancel(ids);
    }

    fn cancel_token(&mut self, token: String) {
        let exchange = self.exchange.clone();
        self.request(
            async move { Reply::TokenCancelled(exchange.cancel_token(token).await) },
            Reply::TokenCancelled(Err("internal error".into())),
        );
    }

    fn pull_all(&mut self, now_ms: i64) {
        self.pending = Default::default();
        self.cancel_where(now_ms, |_| true);
    }

    fn merge(&mut self, at_least: f64, now_ms: i64) {
        if !self.config.paper {
            return self.merge_real(at_least, now_ms);
        }
        let Some(market) = &self.market else { return };
        let slug = market.slug.clone();
        let shares = Side::BOTH.map(|s| self.desk.gate.free_shares(market.token(s)));
        let pairs = shares[0].min(shares[1]);
        if pairs >= at_least {
            let merged = self.desk.gate.merge(&slug, pairs);
            let text = format!("{merged:.2} pairs merged back into dollars");
            self.desk.note(now_ms, EventKind::Note, text);
        }
    }

    fn split(&mut self, pairs: f64, now_ms: i64) {
        if !self.config.paper {
            return self.split_real(pairs, now_ms);
        }
        let size = Size::Shares(pairs);
        let buy = |side| self.intent(side, Action::Buy, Kind::Rest, 50, size);
        let (Some(up), Some(down)) = (buy(Side::Up), buy(Side::Down)) else {
            return;
        };
        match self.desk.gate.split(&up, &down, pairs) {
            Ok(()) => {
                let text = format!("{pairs:.0} dollars split into pairs");
                self.desk.note(now_ms, EventKind::Note, text);
            }
            Err(refusal) => {
                let text = format!("the split was refused: {refusal}");
                self.desk.note(now_ms, EventKind::Refused, text);
            }
        }
    }

    fn tick(&mut self, now_ms: i64) {
        self.desk.expire(now_ms);
        if let Some(market) = &self.market {
            let slug = market.slug.clone();
            // Orders that arrived after their market ended or after the data got old.
            self.cancel_where(now_ms, |order| order.market != slug);
            if self.data_is_old(now_ms) {
                self.pull_all(now_ms);
            }
        }
        self.mark(now_ms);
        self.desk.gate.tick(now_ms);
        if self.halted.is_none() && self.desk.gate.over_loss() {
            self.halted = Some(LOSS_REASON);
            self.desk.note(now_ms, EventKind::Stopped, LOSS_REASON);
        }
        self.settle_closed(now_ms);
        self.sync(now_ms);
        self.sample(now_ms);
    }

    /// Values what is held at the price a buyer offers now.
    fn mark(&mut self, now_ms: i64) {
        let Some(market) = &self.market else { return };
        for side in Side::BOTH {
            if self.book_age(side, now_ms) <= self.desk.gate.max_book_age_ms() {
                let price = self.books[side.index()].best_bid().map_or(0.0, |b| b.0);
                self.desk.gate.mark(market.token(side), price);
            }
        }
    }

    fn settle_closed(&mut self, now_ms: i64) {
        if now_ms < self.next_results_ms {
            return;
        }
        self.next_results_ms = now_ms + RESULTS_EVERY_MS;
        let now_s = now_ms / 1000;
        let closed: Vec<(String, i64)> = self
            .desk
            .gate
            .ledger()
            .markets
            .iter()
            .filter(|(_, m)| !m.holdings.is_empty() && m.ends + 30 < now_s)
            .map(|(slug, m)| (slug.clone(), m.ends))
            .collect();
        for (slug, ends) in closed {
            if now_s > ends + RESULT_WAIT_S {
                self.desk.settle(&slug, None, now_ms);
            } else {
                self.lookups.push(slug);
            }
        }
    }

    fn sync(&mut self, now_ms: i64) {
        let Some(every) = self.config.sync_every_ms else {
            return;
        };
        if self.syncing || now_ms < self.next_sync_ms {
            return;
        }
        self.next_sync_ms = now_ms + every;
        self.syncing = true;
        let (tokens, ids, since) = self.account_question(now_ms);
        let exchange = self.exchange.clone();
        self.request(
            async move { Reply::Account(now_ms, exchange.account(tokens, ids, since).await) },
            Reply::Account(now_ms, Err("internal error".into())),
        );
    }

    fn account_question(&self, now_ms: i64) -> (Vec<String>, Vec<String>, i64) {
        let mut tokens: Vec<String> = self.desk.orders().map(|o| o.intent.token.clone()).collect();
        if let Some(market) = &self.market {
            tokens.extend([market.up_token.clone(), market.down_token.clone()]);
        }
        tokens.sort();
        tokens.dedup();
        let since = (self.started_ms - 10_000).max(now_ms - TRADES_BACK_MS);
        (tokens, self.desk.ids(), since)
    }
}

#[cfg(test)]
mod tests;

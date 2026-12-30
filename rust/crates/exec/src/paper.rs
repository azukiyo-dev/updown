//! A simulated exchange. It reads the public data, fills waiting orders with the same
//! rules as the simulator and never sends anything.

use std::sync::{Mutex, MutexGuard};
use std::time::Duration;

use tokio::time::sleep;
use updown_core::book::{from_cents, to_cents, Book};
use updown_core::clob::ClobMessage;
use updown_core::clock::now_ms;
use updown_core::fills::{Orders, CANCEL_MS, SEND_MS};
use updown_core::market::Market;
use updown_core::{Action, Side};

use crate::exchange::{Account, Cancelled, Exchange, Execution, News, Placed};
use crate::gate::{Approved, Intent, Kind, Size};

/// Time between the decision and the trade of an order that takes.
const TAKE_DELAY: Duration = Duration::from_millis(200);
/// Shares that our own orders took stay gone from the book for this long.
const TAKEN_MS: i64 = 2_000;

struct Waiting {
    id: String,
    token: String,
    /// Holds exactly one order.
    orders: Orders,
}

#[derive(Default)]
struct Sim {
    /// The two tokens of the market, Up first.
    tokens: [String; 2],
    books: [Book; 2],
    waiting: Vec<Waiting>,
    /// `(token, action, time, shares)` of our recent takes.
    taken: Vec<(String, Action, i64, f64)>,
    next: u64,
}

impl Sim {
    fn side(&self, token: &str) -> Option<Side> {
        Side::BOTH
            .into_iter()
            .find(|side| self.tokens[side.index()] == token)
    }

    fn id(&mut self, kind: &str) -> String {
        self.next += 1;
        format!("paper-{kind}-{}", self.next)
    }

    fn place_waiting(&mut self, intent: &Intent, shares: f64, decided_ms: i64) -> Placed {
        let Some(side) = self.side(&intent.token) else {
            return Placed::Refused("this market is over".into());
        };
        let book = &self.books[side.index()];
        let crosses = match intent.action {
            Action::Buy => book.best_ask_cents().is_some_and(|a| intent.cents >= a),
            Action::Sell => book.best_bid_cents().is_some_and(|b| intent.cents <= b),
        };
        if crosses {
            return Placed::Refused("it would have traded at once".into());
        }
        let shown = shown(book, intent.action, intent.cents);
        let mut orders = Orders::default();
        orders.place(side, intent.action, intent.cents, shares, shown, decided_ms);
        let id = self.id("order");
        self.waiting.push(Waiting {
            id: id.clone(),
            token: intent.token.clone(),
            orders,
        });
        Placed::Accepted {
            id,
            shares: 0.0,
            money: 0.0,
        }
    }

    /// Walks the book as far as the limit price.
    fn take(&mut self, intent: &Intent, now_ms: i64) -> Placed {
        let Some(side) = self.side(&intent.token) else {
            return Placed::Refused("this market is over".into());
        };
        self.taken.retain(|t| now_ms - t.2 < TAKEN_MS);
        let mut gone: f64 = self
            .taken
            .iter()
            .filter(|t| t.0 == intent.token && t.1 == intent.action)
            .map(|t| t.3)
            .sum();
        let book = &self.books[side.index()];
        let levels: Vec<(f64, f64)> = match intent.action {
            Action::Buy => book.asks().collect(),
            Action::Sell => book.bids().collect(),
        };
        let (mut shares, mut money) = (0.0, 0.0);
        for (price, size) in levels {
            let beyond = match intent.action {
                Action::Buy => price > intent.price() + 1e-9,
                Action::Sell => price < intent.price() - 1e-9,
            };
            if beyond {
                break;
            }
            let free = (size - gone).max(0.0);
            gone = (gone - size).max(0.0);
            let wanted = match intent.size {
                Size::Shares(all) => all - shares,
                Size::Dollars(all) => (all - money) / price,
            };
            let got = free.min(wanted).max(0.0);
            shares += got;
            money += got * price;
        }
        if shares > 0.0 {
            self.taken
                .push((intent.token.clone(), intent.action, now_ms, shares));
        }
        Placed::Accepted {
            id: self.id("order"),
            shares,
            money,
        }
    }

    fn data(&mut self, message: &ClobMessage, now_ms: i64) -> Vec<News> {
        let mut news = Vec::new();
        match message {
            ClobMessage::Snapshot { token, bids, asks } => {
                if let Some(side) = self.side(token) {
                    self.books[side.index()].snapshot(bids, asks, now_ms);
                    self.book_moved(side, now_ms, &mut news);
                }
            }
            ClobMessage::Change {
                token,
                side: book_side,
                price,
                shares,
            } => {
                if let Some(side) = self.side(token) {
                    self.books[side.index()].change(*book_side, *price, *shares, now_ms);
                    self.book_moved(side, now_ms, &mut news);
                }
            }
            ClobMessage::Trade {
                token,
                price,
                shares,
                taker,
                time_ms,
            } => {
                if let Some(side) = self.side(token) {
                    let at = if *time_ms > 0 { *time_ms } else { now_ms };
                    self.traded(side, to_cents(*price), *shares, *taker, at, &mut news);
                }
            }
            ClobMessage::Lost => self.books = Default::default(),
        }
        news
    }

    fn book_moved(&mut self, side: Side, now_ms: i64, news: &mut Vec<News>) {
        let book = &self.books[side.index()];
        let (bid, ask) = (book.best_bid_cents(), book.best_ask_cents());
        self.waiting.retain_mut(|waiting| {
            let refused = waiting.orders.refuse_crossing(side, bid, ask, now_ms);
            if !refused.is_empty() {
                news.push(News::Gone(waiting.id.clone()));
                return false;
            }
            let terms: Vec<(Action, i64)> = waiting
                .orders
                .resting()
                .filter(|o| o.side == side)
                .map(|o| (o.action, o.cents))
                .collect();
            for (action, cents) in terms {
                let shown = shown(book, action, cents);
                waiting.orders.shorten_queue(side, action, cents, shown);
            }
            true
        });
    }

    fn traded(
        &mut self,
        side: Side,
        cents: i64,
        shares: f64,
        taker: Action,
        at_ms: i64,
        news: &mut Vec<News>,
    ) {
        for at in 0..self.waiting.len() {
            for fill in self.waiting[at]
                .orders
                .on_trade(side, cents, shares, taker, at_ms)
            {
                let trade = self.id("trade");
                news.push(News::Execution(Execution {
                    trade,
                    order: self.waiting[at].id.clone(),
                    token: self.waiting[at].token.clone(),
                    action: fill.action,
                    price: from_cents(fill.cents),
                    shares: fill.shares,
                    time_ms: at_ms,
                    failed: false,
                }));
            }
        }
        for waiting in &mut self.waiting {
            waiting.orders.purge(at_ms);
        }
        self.waiting.retain(|w| w.orders.resting().next().is_some());
    }
}

/// Shares already waiting at a price on the side where our order goes.
fn shown(book: &Book, action: Action, cents: i64) -> f64 {
    match action {
        Action::Buy => book.bid_size(cents),
        Action::Sell => book.ask_size(cents),
    }
}

#[derive(Default)]
pub struct Paper {
    sim: Mutex<Sim>,
}

impl Paper {
    fn sim(&self) -> MutexGuard<'_, Sim> {
        self.sim.lock().unwrap_or_else(|e| e.into_inner())
    }
}

impl Exchange for Paper {
    async fn place(&self, order: Approved) -> Placed {
        let intent = order.intent().clone();
        let decided = now_ms();
        match (intent.kind, intent.size) {
            (Kind::Rest, Size::Shares(shares)) => {
                sleep(Duration::from_millis(SEND_MS as u64)).await;
                self.sim().place_waiting(&intent, shares, decided)
            }
            _ => {
                sleep(TAKE_DELAY).await;
                self.sim().take(&intent, now_ms())
            }
        }
    }

    async fn cancel(&self, ids: Vec<String>) -> Result<Cancelled, String> {
        let at = now_ms();
        for waiting in &mut self.sim().waiting {
            if ids.contains(&waiting.id) {
                waiting.orders.cancel(at, |_| true);
            }
        }
        sleep(Duration::from_millis((SEND_MS + CANCEL_MS) as u64)).await;
        self.sim().waiting.retain(|w| !ids.contains(&w.id));
        Ok(Cancelled {
            done: ids,
            failed: Vec::new(),
        })
    }

    async fn cancel_token(&self, token: String) -> Result<(), String> {
        self.sim().waiting.retain(|w| w.token != token);
        Ok(())
    }

    async fn account(
        &self,
        _tokens: Vec<String>,
        _ids: Vec<String>,
        _since_ms: i64,
    ) -> Result<Account, String> {
        Ok(Account::default())
    }

    async fn holdings(&self, _token: String) -> Result<f64, String> {
        Ok(0.0)
    }

    fn market_data(&self, message: &ClobMessage, now_ms: i64) -> Vec<News> {
        self.sim().data(message, now_ms)
    }

    fn prepare(&self, market: &Market) {
        let mut sim = self.sim();
        let tokens = [market.up_token.clone(), market.down_token.clone()];
        if sim.tokens != tokens {
            sim.tokens = tokens;
            sim.books = Default::default();
            sim.waiting.clear();
        }
    }
}

#[cfg(test)]
mod tests;

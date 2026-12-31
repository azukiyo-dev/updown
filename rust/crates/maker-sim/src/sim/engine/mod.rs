//! Takes the inputs one by one and runs every strategy, each with its own money.

mod books;
mod memory;
mod moves;
mod open_market;
mod quoting;
mod report;
mod settle;
mod signals;
mod trades;

#[cfg(test)]
mod tests;
#[cfg(test)]
mod variant_tests;

pub(crate) use books::mirrored_levels;
pub(crate) use quoting::shown;
pub use report::curve_points;

use std::collections::BTreeMap;
use std::mem;

use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::prices::Prices;
use updown_core::runfiles::{round, Event, EventKind, MarketState};
use updown_core::{Action, Side};

use self::memory::Memory;
use self::open_market::OpenMarket;
use super::{Account, Hand, Input, Model, Order, Orders};
use crate::strategy::{About, Config, Strategy};

/// A market is over for the simulator this many seconds before its end.
const CLOSE_SECONDS: i64 = 3;

#[derive(Clone, Debug)]
pub struct Settings {
    pub asset: String,
    pub minutes: u32,
    /// Money each strategy starts with.
    pub cash: f64,
    /// Whether orders and cancellations are written as events.
    pub log_orders: bool,
}

struct Player {
    strategy: Box<dyn Strategy>,
    about: About,
    config: Config,
    orders: Orders,
    account: Account,
    hand: Hand,
    blocked_until: [i64; 2],
    quoted_ms: i64,
    taken: [bool; 2],
    split_done: bool,
    /// Running short of money is written once per market, not at every trade.
    said_short: bool,
    memory: Memory,
    /// The side a Binance move is about to take the orders off.
    pulled: Option<Side>,
}

pub struct Engine {
    settings: Settings,
    players: Vec<Player>,
    live: Option<OpenMarket>,
    /// The market shown in the state: the open one, or the last one until the next opens.
    followed: Option<MarketState>,
    /// Finished markets that wait for their official result.
    closed: Vec<settle::Closed>,
    prices: Prices,
    events: Vec<Event>,
    now_ms: i64,
    feed_ms: BTreeMap<&'static str, i64>,
    /// How far the oracle is from Binance, in dollars.
    basis: Option<f64>,
    model: Model,
    /// Whether an order that would trade on arrival is refused.
    refuses_crossing: bool,
}

/// An event about one strategy in one market.
fn event(now_ms: i64, kind: EventKind, id: &str, slug: &str) -> Event {
    let mut event = Event::new(now_ms, kind);
    event.strategy = Some(id.into());
    event.market = Some(slug.into());
    event
}

/// An event about one order or one trade.
fn order_event(
    now_ms: i64,
    kind: EventKind,
    id: &str,
    slug: &str,
    (side, action, cents, shares): (Side, Action, i64, f64),
) -> Event {
    let mut event = event(now_ms, kind, id, slug);
    event.side = Some(side);
    event.action = Some(action);
    event.price = Some(cents as f64 / 100.0);
    event.shares = Some(round(shares));
    event
}

fn terms(order: &Order) -> (Side, Action, i64, f64) {
    (order.side, order.action, order.cents, order.left())
}

impl Engine {
    pub fn new(settings: Settings, strategies: Vec<Box<dyn Strategy>>) -> Engine {
        let players = strategies
            .into_iter()
            .map(|strategy| Player {
                about: strategy.about(),
                config: strategy.config(),
                orders: Orders::default(),
                account: Account::new(settings.cash),
                hand: Hand::default(),
                blocked_until: [0; 2],
                quoted_ms: 0,
                taken: [false; 2],
                split_done: false,
                said_short: false,
                memory: Memory::default(),
                pulled: None,
                strategy,
            })
            .collect();
        Engine {
            settings,
            players,
            live: None,
            followed: None,
            closed: Vec::new(),
            prices: Prices::default(),
            events: Vec::new(),
            now_ms: 0,
            feed_ms: BTreeMap::new(),
            basis: None,
            model: Model::default(),
            refuses_crossing: true,
        }
    }

    /// The same with other assumptions about fills. To call before the first input.
    pub fn with_model(mut self, model: Model) -> Engine {
        self.model = model;
        for player in &mut self.players {
            player.orders = Orders::with_model(model);
        }
        self
    }

    /// Lets an order that would trade on arrival wait anyway.
    pub fn without_refusal(mut self) -> Engine {
        self.refuses_crossing = false;
        self
    }

    pub fn handle(&mut self, now_ms: i64, input: Input) {
        self.now_ms = self.now_ms.max(now_ms);
        match input {
            Input::Market(market) => self.open(market),
            Input::Book(message) => self.on_book(message),
            Input::Oracle(message) => {
                self.feed_ms.insert("oracle", self.now_ms);
                match message {
                    OracleMessage::Price { time_ms, value } => self.on_oracle(time_ms, value),
                    OracleMessage::Average { time_ms, value } => {
                        self.prices.add_average(time_ms, value);
                    }
                }
            }
            Input::Binance(price) => self.on_binance(price),
            Input::Winner { slug, side } => self.on_winner(&slug, side),
            Input::Tick => self.on_tick(),
        }
    }

    /// The events written since the last call.
    pub fn take_events(&mut self) -> Vec<Event> {
        mem::take(&mut self.events)
    }

    pub fn account(&self, id: &str) -> Option<&Account> {
        self.player(id).map(|p| &p.account)
    }

    pub fn hand(&self, id: &str) -> Option<&Hand> {
        self.player(id).map(|p| &p.hand)
    }

    pub fn orders(&self, id: &str) -> Option<&Orders> {
        self.player(id).map(|p| &p.orders)
    }

    fn player(&self, id: &str) -> Option<&Player> {
        self.players.iter().find(|p| p.about.id == id)
    }

    fn open(&mut self, market: Market) {
        let same = |live: &OpenMarket| live.market.slug == market.slug;
        if self.live.as_ref().is_some_and(same) {
            return;
        }
        self.close();
        let live = OpenMarket::new(market);
        if live.seconds_left(self.now_ms) <= CLOSE_SECONDS {
            return;
        }
        for player in &mut self.players {
            player.orders.clear();
            player.hand = Hand::default();
            player.blocked_until = [0; 2];
            player.quoted_ms = 0;
            player.taken = [false; 2];
            player.split_done = false;
            player.said_short = false;
            player.memory.new_market();
        }
        self.followed = Some(MarketState {
            slug: live.market.slug.clone(),
            asset: live.market.asset.clone(),
            minutes: live.market.minutes,
            start: live.market.start * 1000,
            end: live.market.end() * 1000,
        });
        self.live = Some(live);
    }

    fn on_tick(&mut self) {
        if let Some(live) = &mut self.live {
            if live.seconds_left(self.now_ms) <= CLOSE_SECONDS {
                self.close();
            } else {
                live.sample_noise(self.now_ms);
                let start_ms = live.market.start * 1000;
                // The average at the start can arrive a little after the start.
                if live.strike.is_none() || self.now_ms < start_ms + 5000 {
                    let known = self.prices.average_at(start_ms);
                    live.strike = known.or(live.strike);
                }
                let now_ms = self.now_ms;
                self.requote_where(|p| now_ms - p.quoted_ms >= p.config.every_ms);
            }
        }
        self.settle_early();
        self.expire();
    }
}

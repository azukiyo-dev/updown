//! The taker: buys the side a sharp Binance move favours when the model expects the
//! book to follow, then sells it early if the exit rule says so.

use serde_json::{json, Map, Value};
use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::runfiles::StrategyKind;
use updown_core::{Action, Side};
use updown_exec::gate::Size;
use updown_exec::strategy::{About, Input, Strategy, View, Wish};

use crate::book::BookEvent;
use crate::exit::{Exit, Position, STOP_S};
use crate::fair::Fair;
use crate::model::Model;
use crate::rules::{
    Buyer, ASKS, DOLLARS, MAX_AT_RISK, MAX_ORDERS_PER_MARKET, MIN_SECONDS_LEFT, MIN_VALUE,
};
use crate::signal::{Jump, Signal};

/// A sale that did not go through is offered again after this long.
const AGAIN_MS: i64 = 1_000;

/// The data only the taker reads.
#[derive(Debug)]
pub enum Data {
    /// A futures trade. `size` is negative when the seller took.
    Futures {
        time_ms: i64,
        price: f64,
        size: f64,
    },
    Spot {
        time_ms: i64,
        price: f64,
    },
    Book(BookEvent),
}

pub struct Taker {
    model: Model,
    exit: Exit,
    signal: Signal,
    fair: Fair,
    buyer: Buyer,
    /// Price to beat of the market, once known.
    strike: Option<f64>,
    positions: [Position; 2],
    /// When each side was last offered for sale.
    offered_ms: [i64; 2],
}

impl Taker {
    pub fn new(model: Model, exit: Exit) -> Taker {
        Taker {
            model,
            exit,
            signal: Signal::default(),
            fair: Fair::default(),
            buyer: Buyer::default(),
            strike: None,
            positions: Default::default(),
            offered_ms: [0; 2],
        }
    }

    fn open(&mut self, market: &Market) {
        self.signal.open(market.end() as f64);
        self.buyer = Buyer::default();
        self.strike = None;
        self.positions = Default::default();
        self.offered_ms = [0; 2];
    }

    fn oracle(&mut self, message: &OracleMessage) {
        match *message {
            OracleMessage::Price { time_ms, value } => {
                let second = time_ms.div_euclid(1000);
                self.signal.on_oracle(second, value);
                self.fair.on_oracle(second, value);
            }
            OracleMessage::Average { time_ms, value } => self.fair.on_average(time_ms, value),
        }
    }

    fn buy(&mut self, jump: &Jump, view: &View, wishes: &mut Vec<Wish>) {
        let value = self.model.predict(&jump.numbers);
        let buying = view.buying[jump.side.index()];
        if let Ok(cents) = self.buyer.decide(jump, value, buying, view.at_risk) {
            wishes.push(Wish::Take {
                side: jump.side,
                action: Action::Buy,
                cents,
                size: Size::Dollars(DOLLARS),
            });
        }
    }

    fn sell(&mut self, view: &View, wishes: &mut Vec<Wish>) {
        let now_s = view.now_ms as f64 / 1000.0;
        for (position, (held, _)) in self.positions.iter_mut().zip(view.held) {
            position.follow(held, now_s);
        }
        if view.seconds_left() <= STOP_S {
            return;
        }
        if self.strike.is_none() {
            self.strike = self.fair.strike(view.market.start, now_s);
        }
        let chance_up = self
            .strike
            .and_then(|strike| self.fair.chance_up(view.market.end(), strike, now_s));
        let Some(chance_up) = chance_up else { return };
        for side in Side::BOTH {
            let i = side.index();
            let chance = if side == Side::Up {
                chance_up
            } else {
                1.0 - chance_up
            };
            let Some(bid) = self.signal.best_bid(side) else {
                continue;
            };
            self.positions[i].check(self.exit, now_s, bid, chance);
            let shares = self.positions[i].to_sell();
            let Some(cents) = self.exit.limit_cents(chance) else {
                continue;
            };
            let reached = bid + 1e-9 >= cents as f64 / 100.0;
            if shares > 0.0 && reached && view.now_ms - self.offered_ms[i] >= AGAIN_MS {
                self.offered_ms[i] = view.now_ms;
                wishes.push(Wish::Take {
                    side,
                    action: Action::Sell,
                    cents,
                    size: Size::Shares(shares),
                });
            }
        }
    }
}

impl Strategy for Taker {
    type Extra = Data;

    fn about(&self) -> About {
        let mut settings = Map::new();
        let mut set = |name: &str, value: Value| {
            settings.insert(name.into(), value);
        };
        set("dollars per order", json!(DOLLARS));
        set("smallest expected gain per share", json!(MIN_VALUE));
        set("lowest ask", json!(ASKS.start()));
        set("highest ask", json!(ASKS.end()));
        set(
            "seconds before the end with no purchase",
            json!(MIN_SECONDS_LEFT),
        );
        set("orders per market", json!(MAX_ORDERS_PER_MARKET));
        set("most dollars at risk", json!(MAX_AT_RISK));
        set("early sale", json!(self.exit.name()));
        About {
            id: "jump".into(),
            name: "Price jumps".into(),
            about: "Buys the side a sharp Binance move favours, when a learned model \
                    expects the book to follow."
                .into(),
            kind: StrategyKind::Price,
            settings,
        }
    }

    fn rests(&self) -> bool {
        false
    }

    fn feed_of(&self, data: &Data) -> Option<&'static str> {
        match data {
            Data::Futures { .. } => Some("futures"),
            Data::Spot { .. } => Some("binance"),
            Data::Book(_) => None,
        }
    }

    fn on_input(
        &mut self,
        input: &Input<Data>,
        view: Option<&View>,
        now_ms: i64,
        wishes: &mut Vec<Wish>,
    ) {
        match input {
            Input::Market(market) => self.open(market),
            Input::Book(ClobMessage::Lost) => self.signal.lost(),
            Input::Oracle(message) => self.oracle(message),
            Input::Extra(Data::Book(event)) => self.signal.on_book(event),
            Input::Extra(Data::Spot { time_ms, price }) => {
                let time_s = *time_ms as f64 / 1000.0;
                self.signal.on_spot(time_s, *price);
                self.fair.on_spot(time_s, *price);
            }
            Input::Extra(Data::Futures {
                time_ms,
                price,
                size,
            }) => {
                let time_s = *time_ms as f64 / 1000.0;
                let now_s = now_ms as f64 / 1000.0;
                let jump = self.signal.on_trade(time_s, *price, *size, now_s);
                if let (Some(jump), Some(view)) = (jump, view) {
                    self.buy(&jump, view, wishes);
                }
            }
            Input::Tick => {
                if let Some(view) = view {
                    self.sell(view, wishes);
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests;

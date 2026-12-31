//! The market maker: one bid on Up and one on Down, and for some presets one ask on
//! each side on what is held.

use std::collections::VecDeque;

use serde_json::{json, Map, Value};
use updown_core::book::Book;
use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::{seen_at, OracleMessage};
use updown_core::prices::Prices;
use updown_core::rules::MIN_ORDER_SHARES;
use updown_core::runfiles::StrategyKind;
use updown_core::{Action, Side};
use updown_exec::strategy::{About, Input, Strategy, View, Wish};

use crate::presets::{Preset, BINANCE_WINDOW_MS, MERGE_PAIRS, ORACLE_COOLDOWN_MS, STOP_S};
use crate::quote::{self, Inventory};

const SAMPLE_EVERY_MS: i64 = 250;
const SAMPLES_KEPT_MS: i64 = 60_000;

pub struct Maker {
    preset: Preset,
    /// Shares of one bid or ask.
    size: f64,
    /// Pairs can be merged: always on paper, only with a permit when the money is real.
    may_merge: bool,
    prices: Prices,
    /// Price to beat of the market, fixed when it opens.
    strike: Option<f64>,
    /// Middle of the Up book over the last minute, for the volatility.
    samples: VecDeque<(i64, f64)>,
    volatility: f64,
    /// Until when each side gets no bid after an oracle move, Up first.
    blocked_until: [i64; 2],
    last_micro: i64,
    next_clock_ms: i64,
}

impl Maker {
    pub fn new(preset: Preset, size: f64, may_merge: bool) -> Maker {
        Maker {
            preset,
            size,
            may_merge,
            prices: Prices::default(),
            strike: None,
            samples: VecDeque::new(),
            volatility: 1.0,
            blocked_until: [0; 2],
            last_micro: 0,
            next_clock_ms: 0,
        }
    }

    fn merges(&self) -> bool {
        self.preset.merge && self.may_merge
    }

    fn oracle(&mut self, message: &OracleMessage, now_ms: i64, wishes: &mut Vec<Wish>) {
        match *message {
            OracleMessage::Average { time_ms, value } => self.prices.add_average(time_ms, value),
            OracleMessage::Price { time_ms, value } => {
                let at = seen_at(time_ms, now_ms);
                let moved = self.prices.add_oracle(at, value);
                // Old prices sent after a connection are no news.
                let (true, Some(up)) = (self.preset.oracle_cancel && at == now_ms, moved) else {
                    return;
                };
                let hurt = if up { Side::Down } else { Side::Up };
                self.blocked_until[hurt.index()] = now_ms + ORACLE_COOLDOWN_MS;
                wishes.push(Wish::Rest {
                    side: hurt,
                    action: Action::Buy,
                    order: None,
                });
            }
        }
    }

    fn open(&mut self, market: &Market, wishes: &mut Vec<Wish>) {
        self.strike = self.prices.average_at(market.start * 1000);
        self.blocked_until = [0; 2];
        self.last_micro = 0;
        self.next_clock_ms = 0;
        if self.preset.split > 0.0 {
            wishes.push(Wish::Split {
                pairs: self.preset.split,
            });
        }
    }

    /// True when the price weighted by the sizes at the top moved by a cent.
    fn micro_moved(&mut self, up: &Book) -> bool {
        let (Some(bid), Some(ask)) = (up.best_bid_cents(), up.best_ask_cents()) else {
            return true;
        };
        let (bids, asks) = (up.bid_size(bid), up.ask_size(ask));
        let micro = if bids + asks > 0.0 {
            ((bid as f64 * asks + ask as f64 * bids) / (bids + asks)).round() as i64
        } else {
            (bid + ask) / 2
        };
        if micro <= 0 || micro == self.last_micro {
            return false;
        }
        self.last_micro = micro;
        true
    }

    fn sample(&mut self, (bid, ask): (i64, i64), now_ms: i64) {
        let old_enough = self
            .samples
            .back()
            .is_none_or(|(at, _)| now_ms - at >= SAMPLE_EVERY_MS);
        if !old_enough || ask <= 1 {
            return;
        }
        self.samples.push_back((now_ms, (bid + ask) as f64 / 2.0));
        while self
            .samples
            .front()
            .is_some_and(|(at, _)| now_ms - at > SAMPLES_KEPT_MS)
        {
            self.samples.pop_front();
        }
        self.volatility = quote::volatility(&self.samples);
    }

    /// The fair price of Up, only once the last minute has started.
    fn fair(&self, market: &Market, seconds_left: i64) -> Option<i64> {
        let strike = self.strike.filter(|k| *k > 0.0)?;
        let mean = self.prices.window_mean(market.end() * 1000)?;
        let spot = self.prices.spot()?;
        Some(quote::oracle_fair(
            seconds_left,
            strike,
            spot,
            mean,
            self.prices.noise(),
        ))
    }

    /// The side a Binance move leaves alone to be quoted, when there is a lead.
    fn favored(&self) -> Option<Side> {
        let lead = self.preset.binance_lead_bps;
        let moved = self.prices.binance_move(BINANCE_WINDOW_MS);
        (lead > 0.0 && moved.abs() >= lead).then_some(if moved > 0.0 {
            Side::Up
        } else {
            Side::Down
        })
    }

    fn quote(&mut self, view: &View, wishes: &mut Vec<Wish>) {
        let top = |book: &Book| Some((book.best_bid_cents()?, book.best_ask_cents()?));
        // Nothing is quoted until both books are there.
        let books = [&view.books[0], &view.books[1]];
        if books.iter().any(|b| b.best_bid().is_none()) {
            return;
        }
        let seconds_left = view.market.end() - view.now_ms / 1000;
        if seconds_left <= STOP_S {
            wishes.push(Wish::PullAll);
            return;
        }
        let tops = books.map(top);
        if self.preset.avellaneda {
            if let Some(up) = tops[0] {
                self.sample(up, view.now_ms);
            }
        }
        let bids = self.bids(view, tops, seconds_left);
        for (side, price) in Side::BOTH.into_iter().zip(bids) {
            wishes.push(Wish::Rest {
                side,
                action: Action::Buy,
                order: price.map(|p| (p, self.size)),
            });
        }
        if self.preset.sell {
            self.asks(view, tops, seconds_left, wishes);
        }
    }

    fn bids(
        &self,
        view: &View,
        tops: [Option<(i64, i64)>; 2],
        seconds_left: i64,
    ) -> [Option<i64>; 2] {
        let preset = &self.preset;
        let avellaneda = tops[0]
            .filter(|(_, ask)| preset.avellaneda && *ask > 1)
            .map(|(bid, ask)| {
                let ahead = (view.held[0].0 - view.held[1].0) / self.size;
                let mid = (bid + ask) as f64 / 2.0;
                quote::avellaneda(mid, ahead, seconds_left, self.volatility)
            });
        let fair = preset
            .oracle_anchor
            .then(|| self.fair(view.market, seconds_left))
            .flatten();
        let favored = self.favored();
        Side::BOTH.map(|side| {
            let i = side.index();
            if view.now_ms < self.blocked_until[i] {
                return None;
            }
            let (other_shares, other_cost) = view.held[1 - i];
            let inventory = Inventory {
                held: view.held[i].0,
                other: other_shares,
                other_price: if other_shares > 0.0 {
                    other_cost / other_shares
                } else {
                    0.0
                },
            };
            let top = tops[i]?;
            if preset.avellaneda {
                let (up, down) = avellaneda?;
                let price = if side == Side::Up { up } else { down };
                return quote::bounded_bid(preset, price, top.1, inventory);
            }
            if favored.is_some_and(|f| f != side) {
                return None;
            }
            let fair = fair.map(|f| if side == Side::Up { f } else { 100 - f });
            quote::book_bid(preset, top, inventory, self.size, fair)
        })
    }

    fn asks(
        &self,
        view: &View,
        tops: [Option<(i64, i64)>; 2],
        seconds_left: i64,
        wishes: &mut Vec<Wish>,
    ) {
        // Shares about to be merged are not offered.
        let pairs = view.held[0].0.min(view.held[1].0);
        let merging = self.merges() && view.can_merge && pairs >= MERGE_PAIRS;
        for side in Side::BOTH {
            let (held, cost) = view.held[side.index()];
            let shares = self.size.min(held.floor());
            // The exchange takes no order under its smallest size.
            let order = (!merging && shares >= MIN_ORDER_SHARES)
                .then(|| quote::ask(tops[side.index()]?, cost / held, seconds_left))
                .flatten()
                .map(|price| (price, shares));
            wishes.push(Wish::Rest {
                side,
                action: Action::Sell,
                order,
            });
        }
    }
}

impl Strategy for Maker {
    type Extra = ();

    fn about(&self) -> About {
        let p = &self.preset;
        let mut settings = Map::new();
        let mut set = |name: &str, value: Value| {
            settings.insert(name.into(), value);
        };
        set("shares per order", json!(self.size));
        set("smallest spread in cents", json!(p.min_spread));
        set("cents over the best bid", json!(p.offset));
        set("most shares ahead on one side", json!(p.skew));
        set("most cents for a pair", json!(p.pair_max));
        set("milliseconds between quotes", json!(p.every_ms));
        set("quotes on book changes", json!(p.on_book_change));
        set("cancels on oracle moves", json!(p.oracle_cancel));
        set("Binance lead in basis points", json!(p.binance_lead_bps));
        set("sells", json!(p.sell));
        set("merges pairs", json!(self.merges()));
        set("seconds before the end with no order", json!(STOP_S));
        About {
            id: p.id.into(),
            name: p.name.into(),
            about: p.about.into(),
            kind: StrategyKind::Making,
            settings,
        }
    }

    fn rests(&self) -> bool {
        true
    }

    fn on_input(
        &mut self,
        input: &Input<()>,
        view: Option<&View>,
        now_ms: i64,
        wishes: &mut Vec<Wish>,
    ) {
        match input {
            Input::Oracle(message) => self.oracle(message, now_ms, wishes),
            Input::Binance(price) => self.prices.add_binance(now_ms, *price),
            Input::Market(market) => self.open(market, wishes),
            Input::Book(ClobMessage::Snapshot { .. } | ClobMessage::Change { .. }) => {
                let Some(view) = view else { return };
                let wanted = if self.preset.only_on_micro_move {
                    self.micro_moved(&view.books[0])
                } else {
                    self.preset.on_book_change
                };
                if wanted {
                    self.quote(view, wishes);
                }
            }
            Input::Tick => {
                let Some(view) = view else { return };
                if now_ms < self.next_clock_ms {
                    return;
                }
                self.next_clock_ms = now_ms + self.preset.every_ms;
                self.quote(view, wishes);
                if self.merges() {
                    wishes.push(Wish::Merge {
                        at_least: MERGE_PAIRS,
                    });
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests;

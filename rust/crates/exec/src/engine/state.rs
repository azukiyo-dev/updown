//! What the bot writes about itself, for `state.json`.

use updown_core::runfiles::{
    round, BotState, Event, Limit, MarketState, Mode, OpenOrder, Position, Status, StrategyState,
};

use super::Engine;
use crate::exchange::Exchange;
use crate::gate::Size;
use crate::strategy::Strategy;

/// Money a simulation starts with when no limit per day is given.
const PAPER_CASH: f64 = 1000.0;
const CURVE_EVERY_MS: i64 = 5_000;
const CURVE_POINTS: usize = 300;

impl<S: Strategy, X: Exchange> Engine<S, X> {
    fn profit(&self) -> f64 {
        round(self.desk.gate.net() - self.start_net)
    }

    /// Adds a point to the curve of the profit.
    pub(super) fn sample(&mut self, now_ms: i64) {
        if self
            .curve
            .last()
            .is_some_and(|p| now_ms - p.0 < CURVE_EVERY_MS)
        {
            return;
        }
        self.curve.push((now_ms, self.profit()));
        if self.curve.len() > CURVE_POINTS {
            let mut keep = false;
            self.curve.retain(|_| {
                keep = !keep;
                keep
            });
        }
    }

    /// The events since the last call.
    pub fn take_events(&mut self) -> Vec<Event> {
        let id = self.strategy.about().id;
        let mut events = self.desk.take_events();
        for event in &mut events {
            event.strategy = Some(id.clone());
        }
        events
    }

    fn limits(&self) -> Vec<Limit> {
        let gate = &self.desk.gate;
        let ledger = gate.ledger();
        let here = self
            .market
            .as_ref()
            .and_then(|m| ledger.markets.get(&m.slug))
            .map_or(0.0, |m| m.spent);
        let limits = gate.limits();
        [
            ("Largest order", gate.largest_order(), limits.max_order),
            ("Spent in this market", here, limits.max_market),
            ("Spent today", ledger.spent, limits.max_day),
            ("Lost today", ledger.loss().max(0.0), limits.max_loss),
        ]
        .into_iter()
        .filter_map(|(name, used, max)| {
            Some(Limit {
                name: name.into(),
                used: round(used),
                max: max?,
            })
        })
        .collect()
    }

    fn strategy_state(&self) -> StrategyState {
        let about = self.strategy.about();
        let ledger = self.desk.gate.ledger();
        let capital = self.desk.gate.limits().max_day.unwrap_or(PAPER_CASH);
        let open = ledger
            .markets
            .values()
            .flat_map(|m| m.holdings.values())
            .map(|h| Position {
                side: h.side,
                shares: round(h.shares),
                price: round(h.cost / h.shares),
            })
            .collect();
        let orders = self
            .desk
            .orders()
            .map(|o| {
                let asked = match o.intent.size {
                    Size::Shares(shares) => shares,
                    Size::Dollars(dollars) => dollars / o.intent.price(),
                };
                OpenOrder {
                    side: o.intent.side,
                    action: o.intent.action,
                    price: o.intent.price(),
                    shares: round((asked - o.filled_shares()).max(0.0)),
                }
            })
            .collect();
        StrategyState {
            id: about.id,
            name: about.name,
            about: about.about,
            kind: about.kind,
            settings: about.settings,
            cash: round(capital - ledger.paid + ledger.received),
            profit: self.profit(),
            fees: round(self.desk.counts.fees),
            trades: self.desk.counts.trades,
            won: self.desk.counts.won,
            lost: self.desk.counts.lost,
            open,
            orders,
            curve: self.curve.clone(),
        }
    }

    pub fn state(&self, bot: &str, status: Status, reason: Option<&str>, now_ms: i64) -> BotState {
        BotState {
            schema: BotState::SCHEMA,
            bot: bot.into(),
            mode: if self.config.paper {
                Mode::Paper
            } else {
                Mode::Real
            },
            status,
            reason: reason.map(String::from),
            pid: std::process::id(),
            started: self.started_ms,
            time: now_ms,
            market: self.market.as_ref().map(|m| MarketState {
                slug: m.slug.clone(),
                asset: m.asset.clone(),
                minutes: m.minutes,
                start: m.start * 1000,
                end: m.end() * 1000,
            }),
            feeds: self
                .seen
                .iter()
                .map(|(feed, at)| (feed.clone(), now_ms - at))
                .collect(),
            limits: self.limits(),
            strategies: vec![self.strategy_state()],
        }
    }
}

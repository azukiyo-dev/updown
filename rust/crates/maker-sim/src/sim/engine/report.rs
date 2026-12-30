//! Turns the engine into the content of `state.json`.

use updown_core::runfiles::{
    round, BotState, Event, EventKind, Mode, OpenOrder, Position, Status, StrategyState,
};
use updown_core::Side;

use super::{Engine, Player};

impl Engine {
    pub fn state(&self, started_ms: i64, status: Status, reason: Option<&str>) -> BotState {
        let strategies = self
            .players
            .iter()
            .enumerate()
            .map(|(i, player)| self.strategy_state(i, player))
            .collect();
        BotState {
            schema: BotState::SCHEMA,
            bot: "maker-sim".into(),
            mode: Mode::Paper,
            status,
            reason: reason.map(String::from),
            pid: std::process::id(),
            started: started_ms,
            time: self.now_ms,
            market: self.followed.clone(),
            feeds: self
                .feed_ms
                .iter()
                .map(|(name, at)| (name.to_string(), self.now_ms - at))
                .collect(),
            limits: Vec::new(),
            strategies,
        }
    }

    /// Cancels every order and writes why the run ends.
    pub fn stop(&mut self, now_ms: i64, reason: &str) {
        self.now_ms = self.now_ms.max(now_ms);
        self.cancel_where(|_| true, |_| true);
        let waiting = self
            .closed
            .iter()
            .filter(|c| c.provisional.is_none())
            .count();
        if waiting > 0 {
            let text = format!("Markets still waiting for their result: {waiting}");
            self.events
                .push(Event::new(self.now_ms, EventKind::Note).text(text));
        }
        self.events
            .push(Event::new(self.now_ms, EventKind::Stopped).text(reason));
    }

    fn strategy_state(&self, index: usize, player: &Player) -> StrategyState {
        let account = &player.account;
        let settings = player
            .strategy
            .settings()
            .into_iter()
            .map(|(name, value)| (name.to_string(), value))
            .collect();
        StrategyState {
            id: player.about.id.into(),
            name: player.about.name.into(),
            about: player.about.text.into(),
            kind: player.about.kind,
            settings,
            cash: round(account.cash),
            profit: round(account.profit),
            fees: round(account.fees),
            trades: account.trades,
            won: account.won,
            lost: account.lost,
            open: self.positions(index, player),
            orders: player
                .orders
                .resting()
                .map(|o| OpenOrder {
                    side: o.side,
                    action: o.action,
                    price: o.cents as f64 / 100.0,
                    shares: round(o.left()),
                })
                .collect(),
            curve: account
                .curve
                .iter()
                .map(|&(at, profit)| (at, round(profit)))
                .collect(),
        }
    }

    /// Shares held now and in the finished markets that have no result yet.
    fn positions(&self, index: usize, player: &Player) -> Vec<Position> {
        let waiting = self
            .closed
            .iter()
            .filter(|c| c.provisional.is_none())
            .map(|c| &c.hands[index]);
        let (mut shares, mut cost) = ([0.0; 2], [0.0; 2]);
        for hand in waiting.chain([&player.hand]) {
            for i in 0..2 {
                shares[i] += hand.shares[i];
                cost[i] += hand.cost[i];
            }
        }
        Side::BOTH
            .into_iter()
            .filter(|side| shares[side.index()] > 1e-9)
            .map(|side| Position {
                side,
                shares: round(shares[side.index()]),
                price: round(cost[side.index()] / shares[side.index()]),
            })
            .collect()
    }
}

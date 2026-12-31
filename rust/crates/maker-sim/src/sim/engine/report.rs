//! Turns the engine into the content of `state.json`.

use updown_core::runfiles::{
    round, BotState, Event, EventKind, Mode, OpenOrder, Position, Status, StrategyState,
};
use updown_core::Side;

use super::{Engine, Player};
use crate::sim::CURVE_POINTS;

/// Points of all the curves of one state together: the file stays small with many
/// strategies.
const STATE_POINTS: usize = 30_000;
/// One curve keeps at least this many.
const LEAST_POINTS: usize = 60;

/// Points of one curve in a state of this many strategies.
pub fn curve_points(strategies: usize) -> usize {
    (STATE_POINTS / strategies.max(1)).clamp(LEAST_POINTS, CURVE_POINTS)
}

/// At most `most` points spread over the curve, the first and the last among them.
fn thinned(curve: &[(i64, f64)], most: usize) -> Vec<(i64, f64)> {
    let last = curve.len().saturating_sub(1);
    let kept = curve.len().min(most);
    (0..kept)
        .map(|i| {
            let (at, profit) = curve[i * last / kept.saturating_sub(1).max(1)];
            (at, round(profit))
        })
        .collect()
}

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
            curve: thinned(&account.curve, curve_points(self.players.len())),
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sim::Settings;
    use crate::strategy;

    fn longest_curve(choice: &str) -> Vec<(i64, f64)> {
        let settings = Settings {
            asset: "btc".into(),
            minutes: 5,
            cash: 300.0,
            log_orders: false,
        };
        let strategies = strategy::select(&[choice.to_string()]).unwrap();
        let mut engine = Engine::new(settings, strategies);
        for player in &mut engine.players {
            player.account.curve = (0..CURVE_POINTS as i64).map(|i| (i, i as f64)).collect();
        }
        let state = engine.state(0, Status::Running, None);
        state.strategies[0].curve.clone()
    }

    #[test]
    fn a_state_of_many_strategies_has_shorter_curves() {
        assert_eq!(longest_curve("standard").len(), 300);
        let thin = longest_curve("all");
        assert_eq!(thin.len(), 80);
        assert_eq!((thin[0], thin[79]), ((0, 0.0), (299, 299.0)));
    }

    #[test]
    fn a_short_curve_is_kept_as_it_is() {
        assert_eq!(thinned(&[], 80), []);
        assert_eq!(thinned(&[(1, 2.0)], 80), [(1, 2.0)]);
        assert_eq!((curve_points(13), curve_points(1000)), (300, 60));
    }
}

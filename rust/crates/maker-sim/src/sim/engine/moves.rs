//! A sharp move of a price pulls the orders it is about to run over.

use updown_core::oracle::seen_at;
use updown_core::prices::Prices;
use updown_core::Side;

use super::Engine;
use crate::strategy::Config;

/// How long a side stays without orders after the oracle moved against it.
const ORACLE_BLOCK_MS: i64 = 500;
/// The weight of a new price in the distance between the oracle and Binance.
const BASIS_WEIGHT: f64 = 0.2;

/// The side whose orders a strategy takes off after the last Binance move.
fn pulled(prices: &Prices, config: &Config) -> Option<Side> {
    if config.cancel_on_binance_bps <= 0.0 {
        return None;
    }
    let moved = prices.binance_move(config.binance_window_ms);
    if moved.abs() < config.cancel_on_binance_bps {
        return None;
    }
    let up = (moved < 0.0) != config.binance_cancels_winning_side;
    Some(if up { Side::Up } else { Side::Down })
}

impl Engine {
    pub(super) fn on_oracle(&mut self, time_ms: i64, value: f64) {
        if let Some(binance) = self.prices.binance_at(time_ms) {
            let seen = value - binance;
            let kept = |old: f64| (1.0 - BASIS_WEIGHT) * old + BASIS_WEIGHT * seen;
            self.basis = Some(self.basis.map_or(seen, kept));
        }
        let at = seen_at(time_ms, self.now_ms);
        let Some(went_up) = self.prices.add_oracle(at, value) else {
            return;
        };
        let losing = if went_up { Side::Down } else { Side::Up };
        let until = self.now_ms + ORACLE_BLOCK_MS;
        self.block(losing, until, |config| config.cancel_on_oracle_move);
    }

    pub(super) fn on_binance(&mut self, price: f64) {
        self.feed_ms.insert("binance", self.now_ms);
        self.prices.add_binance(self.now_ms, price);
        for player in &mut self.players {
            player.pulled = pulled(&self.prices, &player.config);
        }
        for side in Side::BOTH {
            self.cancel_where(|p| p.pulled == Some(side), |order| order.side == side);
        }
        for player in &mut self.players {
            if let Some(side) = player.pulled.take() {
                player.blocked_until[side.index()] = self.now_ms + player.config.binance_block_ms;
            }
        }
    }

    /// Cancels the orders on one side and places none there for a while.
    fn block(&mut self, side: Side, until_ms: i64, applies: impl Fn(&Config) -> bool) {
        self.cancel_where(|p| applies(&p.config), |order| order.side == side);
        for player in &mut self.players {
            if applies(&player.config) {
                player.blocked_until[side.index()] = until_ms;
            }
        }
    }
}

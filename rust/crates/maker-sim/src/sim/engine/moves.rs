//! A sharp move of a price pulls the orders it is about to run over.

use updown_core::oracle::seen_at;
use updown_core::Side;

use super::Engine;
use crate::strategy::Config;

/// How long a side stays without orders after the oracle moved against it.
const ORACLE_BLOCK_MS: i64 = 500;
/// The same after a Binance move.
const BINANCE_BLOCK_MS: i64 = 1500;
const BINANCE_WINDOW_MS: i64 = 2000;

impl Engine {
    pub(super) fn on_oracle(&mut self, time_ms: i64, value: f64) {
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
        let moved = self.prices.binance_move(BINANCE_WINDOW_MS);
        let losing = if moved < 0.0 { Side::Up } else { Side::Down };
        let until = self.now_ms + BINANCE_BLOCK_MS;
        self.block(losing, until, |config| {
            config.cancel_on_binance_bps > 0.0 && moved.abs() >= config.cancel_on_binance_bps
        });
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

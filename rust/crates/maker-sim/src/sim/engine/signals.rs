//! What a strategy is told beyond the books.

use updown_core::fair::{chance_up, FairInput};
use updown_core::prices::Prices;

use super::{OpenMarket, Player};
use crate::strategy::Signals;

/// What is the same for every strategy at one moment.
pub(super) struct MarketSignals {
    /// Chance of Up from the price model, on the last oracle price.
    pub chance_up: Option<f64>,
    pub window_mean: Option<f64>,
    strike: Option<f64>,
    spot: Option<f64>,
    spot_ahead: Option<f64>,
    noise: f64,
    bid_age_ms: [i64; 2],
}

impl MarketSignals {
    pub fn new(live: &OpenMarket, prices: &Prices, basis: Option<f64>, now_ms: i64) -> Self {
        let window_mean = prices.window_mean(live.market.end() * 1000);
        let chance = live.strike.zip(prices.spot()).and_then(|(strike, spot)| {
            chance_up(&FairInput {
                strike,
                spot,
                window_mean,
                noise: prices.noise(),
                seconds_left: live.seconds_left(now_ms),
            })
        });
        MarketSignals {
            chance_up: chance,
            window_mean,
            strike: live.strike,
            spot: prices.spot(),
            spot_ahead: prices.binance_last().zip(basis).map(|(p, b)| p + b),
            noise: prices.noise(),
            bid_age_ms: live.bid_ages(now_ms),
        }
    }

    /// The signals of one strategy.
    pub fn of(&self, player: &mut Player, prices: &Prices, now_ms: i64) -> Signals {
        Signals {
            strike: self.strike,
            spot: self.spot,
            spot_ahead: self.spot_ahead,
            window_mean: self.window_mean,
            oracle_noise: self.noise,
            binance_bps: prices.binance_move(player.config.binance_window_ms),
            bid_age_ms: self.bid_age_ms,
            buys_last_minute: player.memory.buys_last_minute(now_ms),
            toxicity: player.memory.toxicity,
            sold_shares: player.hand.sold,
            sold_dollars: player.hand.received,
            taken: player.taken,
        }
    }
}

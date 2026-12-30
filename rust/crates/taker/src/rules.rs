//! Whether a jump is bought, and up to which price.

use updown_core::Side;

use crate::signal::Jump;

/// Smallest gain the model must expect, in dollars per share.
pub const MIN_VALUE: f64 = 0.04;
pub const MIN_SECONDS_LEFT: f64 = 30.0;
pub const ASKS: std::ops::RangeInclusive<f64> = 0.10..=0.65;
/// The limit price is the ask plus this part of the expected gain.
pub const VALUE_SHARE: f64 = 0.25;
/// And at most this many cents over the ask.
pub const MAX_CENTS_OVER: f64 = 10.0;
/// Size of each purchase.
pub const DOLLARS: f64 = 1.10;
/// Dollars seen at the ask within this time are partly counted as taken by us.
const REPEAT_S: f64 = 0.5;
const REPEAT_WEIGHT: f64 = 0.5;
pub const MAX_ORDERS_PER_MARKET: u32 = 40;
/// Most dollars in shares not yet paid out and in waiting purchases.
pub const MAX_AT_RISK: f64 = 40.0;

/// Why a jump is not bought.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Skip {
    Value,
    TooLate,
    Price,
    /// A purchase of this side has no answer yet.
    Busy,
    /// Not enough shares offered under the limit.
    Thin,
    OrderCount,
    AtRisk,
}

pub fn limit_cents(ask: f64, value: f64) -> i64 {
    let ask = (ask * 100.0 * 100.0).round() / 100.0;
    let wanted = (ask + VALUE_SHARE * value * 100.0 + 1e-9).floor();
    wanted.min((ask + MAX_CENTS_OVER).round()).max(ask.round()) as i64
}

/// What was bought or asked for in the market that is open.
#[derive(Default)]
pub struct Buyer {
    orders: u32,
    /// `(time, dollars)` of the recent purchases, Up first.
    recent: [Vec<(f64, f64)>; 2],
}

impl Buyer {
    /// Returns the limit price in cents when the jump is to be bought. `buying` says that
    /// a purchase of this side is still in flight.
    pub fn decide(
        &mut self,
        jump: &Jump,
        value: f64,
        buying: bool,
        at_risk: f64,
    ) -> Result<i64, Skip> {
        if value < MIN_VALUE {
            return Err(Skip::Value);
        }
        if jump.seconds_left < MIN_SECONDS_LEFT {
            return Err(Skip::TooLate);
        }
        if !ASKS.contains(&jump.ask) {
            return Err(Skip::Price);
        }
        if buying {
            return Err(Skip::Busy);
        }
        let cents = limit_cents(jump.ask, value);
        let limit = cents as f64 / 100.0 + 1e-9;
        let offered: f64 = jump
            .asks
            .iter()
            .take_while(|(price, _)| *price <= limit)
            .map(|(price, shares)| price * shares)
            .sum();
        let recent = &mut self.recent[Side::index(jump.side)];
        recent.retain(|(at, _)| jump.time_s - at <= REPEAT_S);
        let ours: f64 = recent.iter().map(|(_, dollars)| dollars).sum();
        if offered - REPEAT_WEIGHT * ours < 1.0 {
            return Err(Skip::Thin);
        }
        if self.orders >= MAX_ORDERS_PER_MARKET {
            return Err(Skip::OrderCount);
        }
        if at_risk + DOLLARS > MAX_AT_RISK + 1e-9 {
            return Err(Skip::AtRisk);
        }
        recent.push((jump.time_s, DOLLARS));
        self.orders += 1;
        Ok(cents)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::INPUTS;

    fn jump(time_s: f64, ask: f64, shares: f64) -> Jump {
        Jump {
            time_s,
            side: Side::Up,
            seconds_left: 100.0,
            ask,
            numbers: [0.0; INPUTS],
            asks: vec![(ask, shares)],
        }
    }

    fn decide(buyer: &mut Buyer, jump: &Jump, value: f64) -> Result<i64, Skip> {
        buyer.decide(jump, value, false, 0.0)
    }

    #[test]
    fn the_limit_grows_with_the_expected_gain() {
        assert_eq!(limit_cents(0.40, 0.08), 42);
        assert_eq!(limit_cents(0.40, 0.60), 50);
        assert_eq!(limit_cents(0.40, 0.041), 41);
        assert_eq!(limit_cents(0.40, 0.0), 40);
    }

    #[test]
    fn a_jump_must_pass_every_rule() {
        let mut buyer = Buyer::default();
        let good = jump(0.0, 0.40, 100.0);
        assert_eq!(decide(&mut buyer, &good, 0.039), Err(Skip::Value));
        assert_eq!(
            decide(&mut buyer, &jump(0.0, 0.70, 100.0), 0.08),
            Err(Skip::Price)
        );
        let mut late = jump(0.0, 0.40, 100.0);
        late.seconds_left = 29.0;
        assert_eq!(decide(&mut buyer, &late, 0.08), Err(Skip::TooLate));
        assert_eq!(buyer.decide(&good, 0.08, true, 0.0), Err(Skip::Busy));
        assert_eq!(buyer.decide(&good, 0.08, false, 39.0), Err(Skip::AtRisk));
        assert_eq!(decide(&mut buyer, &good, 0.08), Ok(42));
    }

    #[test]
    fn a_thin_level_is_not_bought_twice_at_once() {
        let mut buyer = Buyer::default();
        // 1.20 dollar offered: enough once, not enough while the first purchase counts.
        assert!(decide(&mut buyer, &jump(0.0, 0.40, 3.0), 0.08).is_ok());
        assert_eq!(
            decide(&mut buyer, &jump(0.4, 0.40, 3.0), 0.08),
            Err(Skip::Thin)
        );
        assert!(decide(&mut buyer, &jump(0.6, 0.40, 3.0), 0.08).is_ok());
    }

    #[test]
    fn a_market_gets_forty_orders_at_most() {
        let mut buyer = Buyer::default();
        for i in 0..MAX_ORDERS_PER_MARKET {
            assert!(decide(&mut buyer, &jump(i as f64, 0.40, 100.0), 0.08).is_ok());
        }
        let next = jump(100.0, 0.40, 100.0);
        assert_eq!(decide(&mut buyer, &next, 0.08), Err(Skip::OrderCount));
    }
}

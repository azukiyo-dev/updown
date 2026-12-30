//! When bought shares are sold before the market ends.

use clap::ValueEnum;
use updown_core::rules::taker_fee;

/// Sell when the bid, fee paid, is this much over the fair chance.
pub const OVERVALUE: f64 = 0.125;
/// Sell when the fair chance of the side falls to this.
pub const LOW_CHANCE: f64 = 0.15;
/// Nothing new is sold in the last seconds of a market.
pub const STOP_S: f64 = 3.0;

#[derive(Clone, Copy, Debug, PartialEq, Eq, ValueEnum)]
pub enum Exit {
    /// Sell a side that the market pays more than it is worth
    Overvalued,
    /// Sell a side that has little chance left
    LowChance,
    /// Keep every share until the market is decided
    Hold,
}

impl Exit {
    pub fn name(self) -> &'static str {
        match self {
            Exit::Overvalued => "overvalued",
            Exit::LowChance => "low-chance",
            Exit::Hold => "hold",
        }
    }

    /// True when the rule says to sell. `age_s` is the time since the purchase.
    fn holds(self, age_s: f64, bid: f64, chance: f64) -> bool {
        match self {
            Exit::Overvalued => age_s >= 2.0 && bid - taker_fee(bid, 1.0) - chance >= OVERVALUE,
            Exit::LowChance => age_s >= 3.0 && chance <= LOW_CHANCE,
            Exit::Hold => false,
        }
    }

    /// The lowest price in cents at which selling still follows the rule, so that a bid
    /// that falls away is not sold into.
    pub fn limit_cents(self, chance: f64) -> Option<i64> {
        let wanted = match self {
            Exit::Overvalued => chance + OVERVALUE,
            Exit::LowChance => chance,
            Exit::Hold => return None,
        };
        (1..=99).find(|cents| {
            let price = *cents as f64 / 100.0;
            price - taker_fee(price, 1.0) >= wanted - 1e-12
        })
    }
}

/// Seconds after a purchase of the `step`th look at it: often at first, then less.
fn look_at(step: u32) -> f64 {
    let step = f64::from(step);
    if step < 120.0 {
        0.25 * (step + 1.0)
    } else if step < 210.0 {
        31.0 + (step - 120.0)
    } else {
        125.0 + 5.0 * (step - 210.0)
    }
}

struct Lot {
    bought_s: f64,
    shares: f64,
    step: u32,
    selling: bool,
}

/// The shares of one side, by purchase.
#[derive(Default)]
pub struct Position {
    lots: Vec<Lot>,
}

impl Position {
    /// Takes the number of shares held now. More is a new purchase, fewer is a sale.
    pub fn follow(&mut self, held: f64, now_s: f64) {
        let known: f64 = self.lots.iter().map(|l| l.shares).sum();
        if held > known + 1e-6 {
            self.lots.push(Lot {
                bought_s: now_s,
                shares: held - known,
                step: 0,
                selling: false,
            });
            return;
        }
        let mut gone = known - held;
        // What was being sold goes first.
        for selling in [true, false] {
            for lot in self.lots.iter_mut().filter(|l| l.selling == selling) {
                let taken = lot.shares.min(gone.max(0.0));
                lot.shares -= taken;
                gone -= taken;
            }
        }
        self.lots.retain(|l| l.shares > 1e-6);
    }

    /// Applies the rule to the purchases that are due for a look.
    pub fn check(&mut self, exit: Exit, now_s: f64, bid: f64, chance: f64) {
        for lot in &mut self.lots {
            let age = now_s - lot.bought_s;
            if age < look_at(lot.step) {
                continue;
            }
            while age >= look_at(lot.step) {
                lot.step += 1;
            }
            lot.selling |= exit.holds(age, bid, chance);
        }
    }

    /// Shares the rule wants sold, in whole hundredths.
    pub fn to_sell(&self) -> f64 {
        let shares: f64 = self
            .lots
            .iter()
            .filter(|l| l.selling)
            .map(|l| l.shares)
            .sum();
        (shares * 100.0 + 1e-7).floor() / 100.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_looks_get_further_apart() {
        assert_eq!([look_at(0), look_at(119), look_at(120)], [0.25, 30.0, 31.0]);
        assert_eq!(
            [look_at(209), look_at(210), look_at(211)],
            [120.0, 125.0, 130.0]
        );
    }

    #[test]
    fn an_overvalued_side_is_sold_after_two_seconds() {
        let mut position = Position::default();
        position.follow(2.5, 0.0);
        position.check(Exit::Overvalued, 1.0, 0.70, 0.50);
        assert_eq!(position.to_sell(), 0.0);
        position.check(Exit::Overvalued, 2.0, 0.60, 0.50);
        assert_eq!(position.to_sell(), 0.0);
        position.check(Exit::Overvalued, 2.25, 0.70, 0.50);
        assert_eq!(position.to_sell(), 2.5);
    }

    #[test]
    fn a_side_with_little_chance_is_sold_after_three_seconds() {
        let mut position = Position::default();
        position.follow(2.5, 0.0);
        position.check(Exit::LowChance, 2.75, 0.20, 0.10);
        assert_eq!(position.to_sell(), 0.0);
        position.check(Exit::LowChance, 3.0, 0.20, 0.10);
        assert_eq!(position.to_sell(), 2.5);
        let mut kept = Position::default();
        kept.follow(2.5, 0.0);
        kept.check(Exit::Hold, 10.0, 0.99, 0.0);
        assert_eq!(kept.to_sell(), 0.0);
    }

    #[test]
    fn a_new_purchase_waits_its_own_time_and_sales_are_taken_off() {
        let mut position = Position::default();
        position.follow(2.0, 0.0);
        position.check(Exit::Overvalued, 2.0, 0.70, 0.50);
        position.follow(5.0, 2.0);
        position.check(Exit::Overvalued, 2.5, 0.70, 0.50);
        assert_eq!(position.to_sell(), 2.0);
        // 1.5 shares sold: they come off what was being sold.
        position.follow(3.5, 3.0);
        assert_eq!(position.to_sell(), 0.5);
        position.follow(0.0, 4.0);
        assert_eq!(position.to_sell(), 0.0);
    }

    #[test]
    fn the_sale_stops_where_the_rule_stops() {
        for exit in [Exit::Overvalued, Exit::LowChance] {
            let cents = exit.limit_cents(0.10).unwrap();
            let price = cents as f64 / 100.0;
            let kept = price - taker_fee(price, 1.0);
            let margin = if exit == Exit::Overvalued {
                OVERVALUE
            } else {
                0.0
            };
            assert!(kept >= 0.10 + margin, "{exit:?}");
            let lower = price - 0.01;
            assert!(lower - taker_fee(lower, 1.0) < 0.10 + margin, "{exit:?}");
        }
        assert_eq!(Exit::Overvalued.limit_cents(0.95), None);
        assert_eq!(Exit::Hold.limit_cents(0.5), None);
    }
}

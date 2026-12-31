//! The money of one strategy and what it holds in one market.

use updown_core::rules::maker_rebate;
use updown_core::Side;

pub(crate) const CURVE_POINTS: usize = 300;

/// One purchase, remembered for the strategies that learn from results.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Bought {
    pub seconds_left: i64,
    pub side: Side,
    pub cents: i64,
    pub shares: f64,
}

/// What a strategy holds and earned in one market. Arrays go Up then Down.
#[derive(Clone, Debug, Default)]
pub struct Hand {
    pub shares: [f64; 2],
    pub cost: [f64; 2],
    pub profit: f64,
    pub bought: Vec<Bought>,
    /// Shares sold in this market, and what they were sold for.
    pub sold: [f64; 2],
    pub received: [f64; 2],
    /// True once it traded or split in this market.
    pub used: bool,
}

impl Hand {
    pub fn is_holding(&self) -> bool {
        self.shares.iter().any(|&s| s > 1e-9)
    }

    fn average(&self, side: Side) -> f64 {
        let i = side.index();
        if self.shares[i] > 0.0 {
            self.cost[i] / self.shares[i]
        } else {
            0.0
        }
    }

    fn take(&mut self, side: Side, shares: f64) -> f64 {
        let i = side.index();
        let cost = self.average(side) * shares;
        self.shares[i] -= shares;
        self.cost[i] -= cost;
        if self.shares[i] < 1e-9 {
            (self.shares[i], self.cost[i]) = (0.0, 0.0);
        }
        cost
    }
}

#[derive(Clone, Debug)]
pub struct Account {
    pub cash: f64,
    /// Money won or lost on what is finished, rebates and fees included.
    pub profit: f64,
    pub fees: f64,
    pub trades: u64,
    pub won: u64,
    pub lost: u64,
    pub curve: Vec<(i64, f64)>,
}

impl Account {
    pub fn new(cash: f64) -> Account {
        Account {
            cash,
            profit: 0.0,
            fees: 0.0,
            trades: 0,
            won: 0,
            lost: 0,
            curve: Vec::new(),
        }
    }

    fn earn(&mut self, hand: &mut Hand, amount: f64) {
        self.profit += amount;
        hand.profit += amount;
    }

    /// A waiting order to buy was filled. False when there is not enough money for it.
    pub fn buy(&mut self, hand: &mut Hand, side: Side, cents: i64, shares: f64) -> bool {
        let price = cents as f64 / 100.0;
        let cost = price * shares;
        if self.cash < cost {
            return false;
        }
        let rebate = maker_rebate(price, shares);
        self.cash -= cost - rebate;
        hand.shares[side.index()] += shares;
        hand.cost[side.index()] += cost;
        hand.used = true;
        self.earn(hand, rebate);
        self.trades += 1;
        true
    }

    /// Sells what is held, at most `shares`. `fee` is what the sale costs: a negative fee
    /// is a rebate. Returns the shares sold and the profit of the sale.
    pub fn sell(
        &mut self,
        hand: &mut Hand,
        side: Side,
        cents: i64,
        shares: f64,
        fee: f64,
    ) -> Option<(f64, f64)> {
        let sold = shares.min(hand.shares[side.index()]);
        if sold < 0.001 {
            return None;
        }
        let price = cents as f64 / 100.0;
        hand.sold[side.index()] += sold;
        hand.received[side.index()] += price * sold;
        let received = price * sold - fee;
        let profit = received - hand.take(side, sold);
        self.cash += received;
        self.fees += fee.max(0.0);
        self.trades += 1;
        self.earn(hand, profit);
        Some((sold, profit))
    }

    /// Turns dollars into as many pairs of one Up and one Down share.
    pub fn split(&mut self, hand: &mut Hand, pairs: f64) {
        self.cash -= pairs;
        for i in 0..2 {
            hand.shares[i] += pairs;
            hand.cost[i] += 0.5 * pairs;
        }
        hand.used = true;
    }

    /// Turns each pair of one Up and one Down share back into a dollar.
    pub fn merge(&mut self, hand: &mut Hand) -> Option<(f64, f64)> {
        let pairs = hand.shares[0].min(hand.shares[1]);
        if pairs <= 1e-9 {
            return None;
        }
        let cost = hand.take(Side::Up, pairs) + hand.take(Side::Down, pairs);
        self.cash += pairs;
        self.earn(hand, pairs - cost);
        Some((pairs, pairs - cost))
    }

    /// The market is over. Each share of the winner pays a dollar, `None` pays nothing.
    /// The shares stay in the hand so that the result can still be corrected.
    pub fn pay(&mut self, hand: &mut Hand, winner: Option<Side>) {
        let paid = winner.map_or(0.0, |side| hand.shares[side.index()]);
        self.cash += paid;
        let cost = hand.cost[0] + hand.cost[1];
        self.earn(hand, paid - cost);
    }

    /// The result used to pay a hand was wrong.
    pub fn correct(&mut self, hand: &mut Hand, wrong: Side) {
        let delta = hand.shares[wrong.other().index()] - hand.shares[wrong.index()];
        self.cash += delta;
        self.earn(hand, delta);
    }

    /// Counts a finished market as won or lost.
    pub fn count(&mut self, profit: f64) {
        if profit > 1e-9 {
            self.won += 1;
        } else if profit < -1e-9 {
            self.lost += 1;
        }
    }

    pub fn uncount(&mut self, profit: f64) {
        if profit > 1e-9 {
            self.won = self.won.saturating_sub(1);
        } else if profit < -1e-9 {
            self.lost = self.lost.saturating_sub(1);
        }
    }

    /// Adds a point to the profit curve, thinning old points when there are too many.
    pub fn mark(&mut self, now_ms: i64) {
        if self.curve.len() >= CURVE_POINTS {
            let mut i = 0;
            self.curve.retain(|_| {
                i += 1;
                i % 2 == 1
            });
        }
        self.curve.push((now_ms, self.profit));
    }
}

#[cfg(test)]
mod tests;

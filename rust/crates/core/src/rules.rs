//! Fees and limits of the Up or Down markets. Prices go from 0 to 1.

/// Whoever takes an order pays this rate times `price * (1 - price)` per share.
pub const TAKER_FEE_RATE: f64 = 0.07;
/// Part of that fee paid back to whoever had the order waiting.
pub const MAKER_REBATE: f64 = 0.20;
/// Smallest price step.
pub const TICK: f64 = 0.01;
/// Smallest order that can wait in the book, in shares.
pub const MIN_ORDER_SHARES: f64 = 5.0;
/// Smallest order that takes at once, in dollars.
pub const MIN_TAKER_DOLLARS: f64 = 1.0;
/// Lengths of the markets, in minutes.
pub const MARKET_MINUTES: [u32; 2] = [5, 15];

pub fn taker_fee(price: f64, shares: f64) -> f64 {
    let p = price.clamp(0.0, 1.0);
    TAKER_FEE_RATE * p * (1.0 - p) * shares
}

pub fn maker_rebate(price: f64, shares: f64) -> f64 {
    MAKER_REBATE * taker_fee(price, shares)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_fee_is_highest_in_the_middle_and_nothing_at_the_ends() {
        assert!((taker_fee(0.5, 10.0) - 0.175).abs() < 1e-9);
        assert!(taker_fee(0.5, 10.0) > taker_fee(0.95, 10.0));
        assert_eq!(taker_fee(0.0, 10.0), 0.0);
        assert_eq!(taker_fee(1.0, 10.0), 0.0);
    }

    #[test]
    fn the_rebate_is_a_fifth_of_the_fee_and_mirrors_between_sides() {
        assert!((maker_rebate(0.5, 100.0) - 0.35).abs() < 1e-9);
        assert!((maker_rebate(0.4, 5.0) - maker_rebate(0.6, 5.0)).abs() < 1e-12);
        assert!((maker_rebate(0.85, 5.0) - 0.008925).abs() < 1e-9);
    }
}

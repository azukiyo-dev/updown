//! The fair price of Up: the chance that the average at the end is at or above the average
//! at the start. In the last minute a part of the end average is already known. The rest is
//! guessed from the last price and from how much the price moves in one second.

use crate::Side;

pub struct FairInput {
    /// The average at the start, called the price to beat.
    pub strike: f64,
    pub spot: f64,
    /// Average of the prices already seen in the last minute.
    pub window_mean: Option<f64>,
    /// Typical move in one second, in dollars.
    pub noise: f64,
    pub seconds_left: i64,
}

/// Chance that Up wins, between 0.02 and 0.98. `None` when something is missing.
pub fn chance_up(input: &FairInput) -> Option<f64> {
    if input.strike <= 0.0 || input.spot <= 0.0 {
        return None;
    }
    let known = ((62 - input.seconds_left) as f64 / 60.0).clamp(0.0, 1.0);
    let expected = if known > 0.0 {
        known * input.window_mean? + (1.0 - known) * input.spot
    } else {
        input.spot
    };
    let wait = (input.seconds_left as f64 - 30.0).max(1.0);
    // Half a dollar at most: the floor has to fit an asset of any price.
    let floor = (input.strike * 1e-5).min(0.5);
    let spread = (input.noise * wait.sqrt() * (1.0 - known)).max(floor);
    let p = 1.0 / (1.0 + (-1.702 * (expected - input.strike) / spread).exp());
    Some(p.clamp(0.02, 0.98))
}

/// Which side an average at the start and an average at the end make the winner.
pub fn winner(start_average: f64, end_average: f64) -> Side {
    if end_average >= start_average {
        Side::Up
    } else {
        Side::Down
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(spot: f64, window_mean: Option<f64>, seconds_left: i64) -> FairInput {
        FairInput {
            strike: 100_000.0,
            spot,
            window_mean,
            noise: 3.0,
            seconds_left,
        }
    }

    #[test]
    fn at_the_price_to_beat_it_is_even() {
        let p = chance_up(&input(100_000.0, None, 200)).unwrap();
        assert!((p - 0.5).abs() < 1e-9);
    }

    #[test]
    fn above_is_more_likely_and_more_so_near_the_end() {
        let early = chance_up(&input(100_020.0, None, 250)).unwrap();
        let late = chance_up(&input(100_020.0, None, 70)).unwrap();
        assert!(0.5 < early && early < late);
        assert!(chance_up(&input(99_980.0, None, 250)).unwrap() < 0.5);
    }

    #[test]
    fn in_the_last_minute_the_known_prices_weigh_in() {
        let below = chance_up(&input(100_010.0, Some(99_900.0), 10)).unwrap();
        assert_eq!(below, 0.02);
        assert_eq!(chance_up(&input(100_010.0, None, 10)), None);
    }

    #[test]
    fn a_cheap_asset_is_not_flattened() {
        let p = chance_up(&FairInput {
            strike: 2.0,
            spot: 2.01,
            window_mean: None,
            noise: 0.001,
            seconds_left: 63,
        })
        .unwrap();
        assert!(p > 0.9);
    }

    #[test]
    fn a_missing_price_gives_nothing() {
        assert_eq!(chance_up(&input(0.0, None, 100)), None);
    }

    #[test]
    fn a_tie_goes_to_up() {
        assert_eq!(winner(10.0, 10.0), Side::Up);
        assert_eq!(winner(10.0, 9.9), Side::Down);
    }
}

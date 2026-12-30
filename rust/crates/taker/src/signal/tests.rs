use updown_core::Action;

use super::*;
use crate::model::NAMES;

pub const END: f64 = 1_000.0;

/// A market with 100 seconds left, Up quoted 0.45 / 0.47, a moving oracle price and a
/// futures price at 100000.
pub fn quiet_market() -> Signal {
    let mut signal = Signal::default();
    signal.open(END);
    for second in 780..=900 {
        signal.on_oracle(second, 100_000.0 + (second % 5) as f64);
    }
    signal.on_book(&BookEvent::Photo {
        side: Side::Up,
        time_s: 899.0,
        bids: vec![(0.45, 40.0), (0.44, 10.0)],
        asks: vec![(0.47, 20.0), (0.48, 30.0), (0.60, 9.0)],
    });
    signal.on_spot(899.0, 100_000.0);
    signal.on_trade(899.8, 100_000.0, 0.1, 899.8);
    signal
}

fn number(jump: &Jump, name: &str) -> f64 {
    jump.numbers[NAMES.iter().position(|n| *n == name).unwrap()]
}

#[test]
fn a_sharp_rise_is_described_for_the_up_side() {
    let mut signal = quiet_market();
    let jump = signal.on_trade(900.0, 100_030.0, 0.5, 900.0).unwrap();
    assert_eq!(
        (jump.side, jump.seconds_left, jump.ask),
        (Side::Up, 100.0, 0.47)
    );
    assert_eq!(number(&jump, "jump_dollars"), 30.0);
    assert_eq!(number(&jump, "direction"), 1.0);
    assert_eq!(number(&jump, "mid_before"), 0.46);
    assert_eq!(number(&jump, "done_move"), 0.0);
    assert!(number(&jump, "gap") > 0.06);
    assert_eq!(number(&jump, "signed_volume"), 0.6);
    assert_eq!(number(&jump, "dollars_at_ask"), 9.4);
    assert_eq!(number(&jump, "levels_within_3_cents"), 2.0);
    assert_eq!(number(&jump, "jumps_500ms"), 0.0);
    assert_eq!(jump.asks, [(0.47, 20.0), (0.48, 30.0), (0.60, 9.0)]);
    // The next one, a little later, knows about the first.
    let next = signal.on_trade(900.02, 100_040.0, 0.5, 900.02).unwrap();
    assert_eq!(number(&next, "jumps_500ms"), 1.0);
    assert!((number(&next, "burst_age") - 0.02).abs() < 1e-6);
}

#[test]
fn a_sharp_fall_is_described_for_the_down_side_from_the_up_book() {
    let mut signal = quiet_market();
    let jump = signal.on_trade(900.0, 99_970.0, -0.5, 900.0).unwrap();
    assert_eq!(jump.side, Side::Down);
    assert!((jump.ask - 0.55).abs() < 1e-9);
    assert_eq!(jump.asks, [(0.55, 40.0), (0.56, 10.0)]);
    assert!((number(&jump, "signed_volume") - 0.4).abs() < 1e-9);
}

#[test]
fn no_jump_for_a_small_move_a_book_that_followed_or_too_little_data() {
    let mut signal = quiet_market();
    assert!(signal.on_trade(900.0, 100_005.0, 0.5, 900.0).is_none());
    // The book already moved up: nothing left to gain.
    signal.on_book(&BookEvent::Changes {
        side: Side::Up,
        time_s: 899.95,
        entries: 5,
        changes: vec![
            (Action::Buy, 0.97, 5.0),
            (Action::Sell, 0.47, 0.0),
            (Action::Sell, 0.48, 0.0),
            (Action::Sell, 0.60, 0.0),
            (Action::Sell, 0.98, 5.0),
        ],
        best: Some((0.97, 0.98)),
    });
    assert!(signal.on_trade(900.02, 100_030.0, 0.5, 900.02).is_none());
    // Without the oracle there is no volatility.
    let mut blind = Signal::default();
    blind.open(END);
    blind.on_trade(899.8, 100_000.0, 0.1, 899.8);
    assert!(blind.on_trade(900.0, 100_030.0, 0.5, 900.0).is_none());
}

#[test]
fn a_new_market_or_a_lost_socket_forgets_the_books() {
    let mut signal = quiet_market();
    assert_eq!(signal.best_bid(Side::Up), Some(0.45));
    assert_eq!(signal.best_bid(Side::Down), Some(0.53));
    signal.lost();
    assert_eq!(signal.best_bid(Side::Up), None);
    assert!(signal.on_trade(900.0, 100_030.0, 0.5, 900.0).is_none());
}

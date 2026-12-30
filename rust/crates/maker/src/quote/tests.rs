use super::*;
use crate::presets::find;

fn preset(id: &str) -> Preset {
    find(id).unwrap()
}

fn holding(held: f64, other: f64, other_price: f64) -> Inventory {
    Inventory {
        held,
        other,
        other_price,
    }
}

#[test]
fn the_avellaneda_bids_lean_away_from_the_inventory() {
    assert_eq!(avellaneda(42.0, 0.0, 150, 1.0), (41, 57));
    assert_eq!(avellaneda(42.0, 2.0, 150, 4.0), (39, 59));
    assert_eq!(avellaneda(42.0, -2.0, 150, 4.0), (43, 55));
    assert_eq!(avellaneda(42.0, 0.0, 150, 4.0), (41, 57));
    assert_eq!(avellaneda(50.0, 0.0, 0, 3.0).0, 49);
    // More time than a market lasts counts as a whole market.
    assert_eq!(
        avellaneda(50.0, 0.0, 300, 3.0),
        avellaneda(50.0, 0.0, 9999, 3.0)
    );
}

#[test]
fn the_bid_follows_the_book_and_needs_a_spread() {
    let none = Inventory::default();
    assert_eq!(
        book_bid(&preset("spread-3"), (40, 43), none, 5.0, None),
        Some(40)
    );
    assert_eq!(
        book_bid(&preset("spread-3"), (40, 42), none, 5.0, None),
        None
    );
    assert_eq!(
        book_bid(&preset("step-in"), (40, 43), none, 5.0, None),
        Some(41)
    );
    // Never at the ask or over it.
    assert_eq!(
        book_bid(&preset("step-in"), (41, 43), none, 5.0, None),
        Some(42)
    );
}

#[test]
fn a_side_far_ahead_is_not_bought_and_a_pair_is_capped() {
    let skew = preset("skew");
    let ahead = holding(16.0, 0.0, 0.0);
    assert_eq!(book_bid(&skew, (40, 43), ahead, 5.0, None), None);
    assert_eq!(
        book_bid(&preset("two-sided"), (40, 43), ahead, 5.0, None),
        Some(40)
    );
    // The other side cost 70 cents: at most 27 for this one.
    let behind = holding(0.0, 5.0, 0.70);
    assert_eq!(book_bid(&skew, (40, 43), behind, 5.0, None), Some(27));
    let costly = holding(0.0, 5.0, 0.98);
    assert_eq!(book_bid(&skew, (40, 43), costly, 5.0, None), None);
}

#[test]
fn refill_bids_one_cent_lower_for_each_order_bought() {
    let refill = preset("refill");
    let bid = |held| book_bid(&refill, (40, 43), holding(held, held, 0.5), 5.0, None).unwrap();
    assert_eq!([bid(0.0), bid(4.9), bid(5.0), bid(15.0)], [40, 40, 39, 37]);
}

#[test]
fn the_anchor_bids_under_the_fair_price_or_the_middle() {
    let anchor = preset("anchor");
    let none = Inventory::default();
    assert_eq!(book_bid(&anchor, (40, 46), none, 5.0, Some(43)), Some(42));
    assert_eq!(book_bid(&anchor, (40, 46), none, 5.0, None), Some(42));
    assert_eq!(book_bid(&anchor, (40, 46), none, 5.0, Some(90)), Some(45));
}

#[test]
fn the_ask_covers_the_price_paid_until_the_side_is_doomed() {
    assert_eq!(ask((50, 53), 0.55, 200), Some(57));
    assert_eq!(ask((60, 63), 0.40, 200), Some(61));
    assert_eq!(ask((20, 23), 0.55, 80), Some(21));
    assert_eq!(ask((60, 63), 0.55, 80), Some(61));
    assert_eq!(ask((99, 100), 0.55, 200), None);
}

#[test]
fn the_volatility_needs_eight_samples() {
    let mut samples: VecDeque<(i64, f64)> = (0..7).map(|i| (i * 1000, 40.0)).collect();
    assert_eq!(volatility(&samples), 1.0);
    samples.push_back((7000, 40.0));
    assert_eq!(volatility(&samples), 0.05);
    let moving: VecDeque<(i64, f64)> = (0..9)
        .map(|i| (i * 1000, 40.0 + (i % 2) as f64 * 2.0))
        .collect();
    assert!((volatility(&moving) - 2.0).abs() < 1e-9);
}

#[test]
fn the_oracle_price_settles_as_the_window_fills() {
    assert_eq!(oracle_fair(200, 100.0, 100.0, 100.0, 3.0), 50);
    assert!(oracle_fair(200, 100.0, 130.0, 130.0, 3.0) > 60);
    assert_eq!(oracle_fair(2, 100.0, 90.0, 110.0, 3.0), 98);
    assert_eq!(oracle_fair(2, 100.0, 110.0, 90.0, 3.0), 2);
}

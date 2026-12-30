use super::*;

const END: i64 = 10_000;
const START: i64 = END - 300;

/// Oracle and Binance prices for 16 minutes up to `until`, wiggling around `level`.
fn prices(until: i64, level: f64) -> Fair {
    let mut fair = Fair::default();
    for second in until - 960..=until {
        let price = level + (second % 7) as f64 - 3.0;
        fair.on_oracle(second, price);
        fair.on_spot(second as f64, price);
    }
    fair
}

#[test]
fn the_official_average_is_the_price_to_beat() {
    let mut fair = prices(START + 20, 100.0);
    fair.on_average((START - 1) * 1000, 99.0);
    fair.on_average(START * 1000, 101.0);
    fair.on_average((START + 1) * 1000, 102.0);
    assert_eq!(fair.strike(START, START as f64 + 1.0), Some(101.0));
}

#[test]
fn without_it_the_average_is_rebuilt_after_fifteen_seconds() {
    let fair = prices(START + 20, 100.0);
    assert_eq!(fair.strike(START, START as f64 + 14.0), None);
    let rebuilt = fair.strike(START, START as f64 + 15.0).unwrap();
    assert!((rebuilt - 100.0).abs() < 0.2);
    assert_eq!(Fair::default().strike(START, START as f64 + 20.0), None);
}

#[test]
fn a_price_far_from_the_one_to_beat_makes_the_side_likely() {
    for (until, now) in [(END - 150, END - 149), (END - 20, END - 19)] {
        let fair = prices(until, 100.0);
        let chance = |strike| fair.chance_up(END, strike, now as f64).unwrap();
        assert!((chance(100.0) - 0.5).abs() < 0.3);
        assert!(chance(50.0) > 0.99);
        assert!(chance(150.0) < 0.01);
        assert!(chance(99.5) >= chance(100.5));
    }
}

#[test]
fn binance_ahead_of_the_oracle_raises_the_chance() {
    let now = (END - 150) as f64;
    let mut fair = prices(END - 151, 100.0);
    let before = fair.chance_up(END, 100.0, now).unwrap();
    fair.on_spot((END - 151) as f64, 120.0);
    assert!(fair.chance_up(END, 100.0, now).unwrap() > before);
}

#[test]
fn too_little_history_gives_no_chance() {
    let mut fair = Fair::default();
    fair.on_oracle(END - 100, 100.0);
    assert_eq!(fair.chance_up(END, 100.0, (END - 99) as f64), None);
    assert_eq!(fair.chance_up(END, 100.0, (END - 10) as f64), None);
}

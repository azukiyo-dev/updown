use super::*;

const LIVE: i64 = SEND_MS + LIVE_MS;

fn bid(cents: i64, shown: f64) -> Orders {
    let mut orders = Orders::default();
    orders.place(Side::Up, Action::Buy, cents, 5.0, shown, 0);
    orders
}

fn sell_up(orders: &mut Orders, cents: i64, shares: f64, at_ms: i64) -> Vec<Fill> {
    orders.on_trade(Side::Up, cents, shares, Action::Sell, at_ms)
}

fn filled(fills: &[Fill]) -> f64 {
    fills.iter().map(|f| f.shares).sum()
}

#[test]
fn nothing_fills_before_the_order_has_arrived() {
    let mut orders = bid(40, 1.0);
    assert!(sell_up(&mut orders, 39, 100.0, LIVE - 1).is_empty());
    assert_eq!(filled(&sell_up(&mut orders, 39, 100.0, LIVE)), 5.0);
}

#[test]
fn the_shares_in_front_are_served_first() {
    let mut orders = bid(40, 12.0);
    assert!(sell_up(&mut orders, 40, 10.0, LIVE).is_empty());
    assert_eq!(filled(&sell_up(&mut orders, 40, 4.0, LIVE)), 2.0);
    assert_eq!(filled(&sell_up(&mut orders, 40, 50.0, LIVE)), 3.0);
    assert_eq!(orders.resting().count(), 0);
}

#[test]
fn a_trade_through_the_price_fills_whatever_the_queue() {
    let mut orders = bid(40, 500.0);
    assert_eq!(filled(&sell_up(&mut orders, 39, 2.0, LIVE)), 2.0);
    assert_eq!(filled(&sell_up(&mut orders, 39, 20.0, LIVE)), 3.0);
}

#[test]
fn a_trade_at_a_better_price_does_not_reach_us() {
    let mut orders = bid(40, 0.0);
    assert!(sell_up(&mut orders, 41, 100.0, LIVE).is_empty());
}

#[test]
fn a_taker_on_the_same_side_as_us_does_not_fill_us() {
    let mut orders = bid(40, 0.0);
    assert!(orders
        .on_trade(Side::Up, 39, 100.0, Action::Buy, LIVE)
        .is_empty());
}

#[test]
fn a_new_price_has_a_queue_of_twenty_shares() {
    let mut orders = bid(40, 0.0);
    assert!(sell_up(&mut orders, 40, 20.0, LIVE).is_empty());
    assert_eq!(filled(&sell_up(&mut orders, 40, 23.0, LIVE)), 3.0);
}

#[test]
fn a_trade_of_the_other_token_is_the_same_trade_seen_from_the_other_side() {
    // Buying Down at 61 is selling Up at 39.
    let mut orders = bid(40, 500.0);
    let fills = orders.on_trade(Side::Down, 61, 5.0, Action::Buy, LIVE);
    assert_eq!(filled(&fills), 5.0);
    assert_eq!((fills[0].side, fills[0].cents), (Side::Up, 40));
}

#[test]
fn an_order_to_sell_is_filled_by_buyers() {
    let mut orders = Orders::default();
    orders.place(Side::Down, Action::Sell, 60, 5.0, 3.0, 0);
    assert!(orders
        .on_trade(Side::Down, 60, 10.0, Action::Sell, LIVE)
        .is_empty());
    let fills = orders.on_trade(Side::Down, 60, 4.0, Action::Buy, LIVE);
    assert_eq!(filled(&fills), 1.0);
    assert_eq!(fills[0].action, Action::Sell);
}

#[test]
fn a_shorter_level_moves_us_forward_and_a_longer_one_does_not() {
    let mut orders = bid(40, 100.0);
    orders.shorten_queue(Side::Up, Action::Buy, 40, 4.0);
    orders.shorten_queue(Side::Up, Action::Buy, 40, 900.0);
    assert_eq!(filled(&sell_up(&mut orders, 40, 6.0, LIVE)), 2.0);
}

#[test]
fn a_cancelled_order_can_still_fill_until_the_cancellation_lands() {
    let mut orders = bid(40, 0.0);
    assert_eq!(orders.cancel(1000, |_| true).len(), 1);
    assert_eq!(orders.resting().count(), 0);
    let lands = 1000 + SEND_MS + CANCEL_MS;
    assert_eq!(filled(&sell_up(&mut orders, 39, 1.0, lands - 1)), 1.0);
    assert!(sell_up(&mut orders, 39, 1.0, lands).is_empty());
    assert!(orders.cancel(lands, |_| true).is_empty());
}

#[test]
fn an_order_that_would_take_when_it_arrives_is_refused() {
    let mut orders = bid(40, 0.0);
    let early = orders.refuse_crossing(Side::Up, Some(38), Some(40), LIVE - 1);
    assert!(early.is_empty());
    let refused = orders.refuse_crossing(Side::Up, Some(38), Some(40), LIVE);
    assert_eq!(refused.len(), 1);
    assert_eq!(orders.resting().count(), 0);
}

#[test]
fn an_accepted_order_stays_when_the_ask_reaches_it_later() {
    let mut orders = bid(40, 0.0);
    assert!(orders
        .refuse_crossing(Side::Up, Some(38), Some(41), LIVE)
        .is_empty());
    assert!(orders
        .refuse_crossing(Side::Up, Some(38), Some(40), LIVE + 1)
        .is_empty());
    assert_eq!(orders.resting().count(), 1);
}

#[test]
fn an_order_to_sell_under_the_best_bid_is_refused() {
    let mut orders = Orders::default();
    orders.place(Side::Up, Action::Sell, 40, 5.0, 0.0, 0);
    assert_eq!(
        orders
            .refuse_crossing(Side::Up, Some(40), Some(45), LIVE)
            .len(),
        1
    );
}

fn with(model: Model, shown: f64) -> Orders {
    let mut orders = Orders::with_model(model);
    orders.place(Side::Up, Action::Buy, 40, 5.0, shown, 0);
    orders
}

#[test]
fn the_delays_can_be_changed() {
    let slow = Model {
        send_ms: 500,
        live_ms: 0,
        cancel_ms: 100,
        ..Model::default()
    };
    let mut orders = with(slow, 0.0);
    assert!(sell_up(&mut orders, 39, 100.0, 499).is_empty());
    let cancelled = orders.cancel(500, |_| true);
    assert_eq!(cancelled.len(), 1);
    assert_eq!(filled(&sell_up(&mut orders, 39, 1.0, 1099)), 1.0);
    assert!(sell_up(&mut orders, 39, 1.0, 1100).is_empty());
}

#[test]
fn the_queue_in_front_can_be_made_longer_or_shorter() {
    let half = Model {
        queue_factor: 0.5,
        ..Model::default()
    };
    let mut orders = with(half, 12.0);
    assert_eq!(filled(&sell_up(&mut orders, 40, 8.0, LIVE)), 2.0);
    let mut orders = with(half, 100.0);
    orders.shorten_queue(Side::Up, Action::Buy, 40, 10.0);
    assert_eq!(filled(&sell_up(&mut orders, 40, 8.0, LIVE)), 3.0);
}

#[test]
fn a_new_price_can_have_another_queue() {
    let empty = Model {
        new_level_queue: 0.0,
        ..Model::default()
    };
    let mut orders = with(empty, 0.0);
    assert_eq!(filled(&sell_up(&mut orders, 40, 3.0, LIVE)), 3.0);
}

#[test]
fn fills_can_be_limited_to_trades_through_the_price() {
    let strict = Model {
        fills_at_price: false,
        ..Model::default()
    };
    let mut orders = with(strict, 0.0);
    assert!(sell_up(&mut orders, 40, 1000.0, LIVE).is_empty());
    assert_eq!(filled(&sell_up(&mut orders, 39, 1000.0, LIVE)), 5.0);
}

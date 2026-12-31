//! What the engine does for the settings that only variants have.

use updown_core::market::Market;

use super::tests::{at, Game};
use super::*;
use crate::sim::Model;

fn prices(game: &Game, id: &str, side: Side) -> Vec<i64> {
    let resting = game.resting(id).into_iter();
    resting.filter(|o| o.0 == side).map(|o| o.2).collect()
}

/// A pair seller that has split its pairs and waits on both sides.
fn selling(id: &str) -> Game {
    let mut game = Game::new(id);
    game.now = at(1);
    game.books((40, 41), (59, 60));
    game.wait_until(at(2));
    // The orders reach the exchange and the next book accepts them.
    game.now += 200;
    game.books((40, 41), (59, 60));
    game
}

#[test]
fn a_price_move_strategy_waits_for_the_middle_to_move() {
    let id = "book-moves";
    let mut game = Game::new(id);
    game.now = at(1);
    game.books((40, 44), (56, 60));
    assert_eq!(prices(&game, id, Side::Up), [40]);
    // The best bid moves but the middle stays at 42.
    game.book("up", 41, 43);
    assert_eq!(prices(&game, id, Side::Up), [40]);
    game.book("up", 43, 47);
    assert_eq!(prices(&game, id, Side::Up), [43]);
}

#[test]
fn a_variant_sets_how_long_a_side_stays_off_after_a_binance_move() {
    for (id, back_after) in [("binance-cancel-5bps", 3), ("binance-5bps-block-6s", 8)] {
        let mut game = Game::new(id);
        game.now = at(1);
        game.books((40, 45), (55, 60));
        game.send(Input::Binance(100_000.0));
        game.now += 100;
        game.send(Input::Binance(99_900.0));
        assert!(prices(&game, id, Side::Up).is_empty(), "{id}");
        assert_eq!(prices(&game, id, Side::Down), [55], "{id}");
        game.wait_until(at(back_after));
        assert!(!prices(&game, id, Side::Up).is_empty(), "{id}");
    }
}

#[test]
fn a_binance_fall_pulls_the_down_ask_of_a_pair_seller() {
    let id = "pairs-binance-cancel-5bps";
    let mut game = selling(id);
    assert_eq!(game.resting(id).len(), 2);
    game.send(Input::Binance(100_000.0));
    game.now += 100;
    game.send(Input::Binance(99_900.0));
    assert!(prices(&game, id, Side::Down).is_empty());
    assert_eq!(prices(&game, id, Side::Up), [41]);
}

#[test]
fn an_order_one_cent_off_can_keep_its_place() {
    let id = "pairs-keep-1c";
    let mut game = selling(id);
    assert_eq!(prices(&game, id, Side::Up), [41]);
    game.book("up", 41, 42);
    game.wait_until(at(3));
    assert_eq!(prices(&game, id, Side::Up), [41]);
    game.book("up", 42, 43);
    game.wait_until(at(4));
    assert_eq!(prices(&game, id, Side::Up), [43]);
}

#[test]
fn a_patient_variant_moves_only_when_the_change_lasts() {
    let id = "pairs-wait-3s";
    let mut game = selling(id);
    game.book("up", 43, 45);
    game.wait_until(at(3));
    game.wait_until(at(5));
    assert_eq!(prices(&game, id, Side::Up), [41]);
    game.wait_until(at(7));
    assert_eq!(prices(&game, id, Side::Up), [45]);
}

#[test]
fn a_young_best_price_is_not_joined() {
    let id = "pairs-price-2s-old";
    let mut game = selling(id);
    assert!(game.resting(id).is_empty());
    game.wait_until(at(4));
    assert_eq!(game.resting(id).len(), 2);
}

#[test]
fn purchases_are_paced_over_a_minute() {
    let id = "at-most-2-buys-a-minute";
    let mut game = Game::new(id);
    game.now = at(1);
    game.books((40, 45), (55, 60));
    game.sold_into("up", 40);
    game.wait_until(at(3));
    game.sold_into("up", 40);
    game.wait_until(at(5));
    assert!(game.resting(id).is_empty());
    game.wait_until(at(70));
    assert_eq!(game.resting(id).len(), 2);
}

#[test]
fn a_price_that_moves_against_a_purchase_makes_the_next_bids_lower() {
    let id = "cautious-after-losses";
    let mut game = Game::new(id);
    game.now = at(1);
    game.books((40, 44), (56, 60));
    game.sold_into("up", 40);
    game.books((30, 34), (66, 70));
    assert_eq!(prices(&game, id, Side::Up), [30]);
    game.wait_until(at(13));
    // Ten cents lost, of which a fifth counts, three cents lower for each.
    assert_eq!(prices(&game, id, Side::Up), [24]);
}

#[test]
fn what_was_sold_sets_the_least_price_of_the_other_side() {
    let id = "pair-floor-102";
    let mut game = selling(id);
    // Nothing sold yet: each side needs 51.
    assert_eq!(game.resting(id), [(Side::Down, Action::Sell, 60)]);
    game.now += 200;
    game.trade("down", 61, 5.0, Action::Buy);
    assert_eq!(game.engine.hand(id).unwrap().sold, [0.0, 5.0]);
    game.book("up", 41, 42);
    game.wait_until(at(4));
    // Down went for 60, so Up now needs 42.
    assert_eq!(prices(&game, id, Side::Up), [42]);
}

#[test]
fn the_binance_price_reaches_the_model_before_the_oracle_does() {
    let bids = |id: &str| {
        let mut game = Game::new(id);
        game.average(0, 100_000.0);
        game.now = at(240);
        game.send(Input::Binance(100_010.0));
        game.oracle(100_000.0);
        game.books((20, 80), (20, 80));
        game.now = at(241);
        game.send(Input::Binance(100_060.0));
        game.wait_until(at(243));
        prices(&game, id, Side::Up)
    };
    let plain = bids("model-bids");
    let ahead = bids("model-bids-binance-spot");
    assert!(ahead > plain, "{ahead:?} and {plain:?}");
}

#[test]
fn the_fill_assumptions_can_be_changed() {
    let settings = Settings {
        asset: "btc".into(),
        minutes: 5,
        cash: 300.0,
        log_orders: true,
    };
    let strategies = crate::strategy::select(&["two-sided".to_string()]).unwrap();
    let slow = Model {
        send_ms: 500,
        ..Model::default()
    };
    let engine = Engine::new(settings, strategies).with_model(slow);
    let mut game = Game { engine, now: at(1) };
    game.send(Input::Market(Market {
        slug: "btc-updown-5m-1800000000".into(),
        asset: "btc".into(),
        minutes: 5,
        start: at(0) / 1000,
        up_token: "up".into(),
        down_token: "down".into(),
        condition_id: String::new(),
    }));
    game.books((40, 45), (55, 60));
    let orders = game.events(EventKind::Order);
    assert_eq!(orders[0].delay, Some(580));
    // Not yet at the exchange: a trade under the price fills nothing.
    game.now += 300;
    game.trade("up", 39, 5.0, Action::Sell);
    assert!(game.events(EventKind::Fill).is_empty());
}

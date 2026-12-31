use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::rules::maker_rebate;
use updown_core::runfiles::Status;

use super::*;
use crate::strategy;

/// Start of the test market, in seconds.
const START: i64 = 1_800_000_000;
const SLUG: &str = "btc-updown-5m-1800000000";

/// A time this many seconds after the start, in milliseconds.
pub(super) fn at(seconds: i64) -> i64 {
    (START + seconds) * 1000
}

pub(super) struct Game {
    pub(super) engine: Engine,
    pub(super) now: i64,
}

impl Game {
    pub(super) fn new(id: &str) -> Game {
        let settings = Settings {
            asset: "btc".into(),
            minutes: 5,
            cash: 300.0,
            log_orders: true,
        };
        let strategies = strategy::select(&[id.to_string()]).unwrap();
        let mut game = Game {
            engine: Engine::new(settings, strategies),
            now: at(0),
        };
        game.send(Input::Market(Market {
            slug: SLUG.into(),
            asset: "btc".into(),
            minutes: 5,
            start: START,
            up_token: "up".into(),
            down_token: "down".into(),
            condition_id: String::new(),
        }));
        game
    }

    pub(super) fn send(&mut self, input: Input) {
        self.engine.handle(self.now, input);
    }

    pub(super) fn wait_until(&mut self, now: i64) {
        self.now = now;
        self.send(Input::Tick);
    }

    /// One level of 10 shares on each side of one token, in cents.
    pub(super) fn book(&mut self, token: &str, bid: i64, ask: i64) {
        self.send(Input::Book(ClobMessage::Snapshot {
            token: token.into(),
            bids: vec![(bid as f64 / 100.0, 10.0)],
            asks: vec![(ask as f64 / 100.0, 10.0)],
        }));
    }

    pub(super) fn books(&mut self, up: (i64, i64), down: (i64, i64)) {
        self.book("up", up.0, up.1);
        self.book("down", down.0, down.1);
    }

    pub(super) fn trade(&mut self, token: &str, cents: i64, shares: f64, taker: Action) {
        self.send(Input::Book(ClobMessage::Trade {
            token: token.into(),
            price: cents as f64 / 100.0,
            shares,
            taker,
            time_ms: 0,
        }));
    }

    /// Fills the waiting bid on `token` by trading under it.
    pub(super) fn sold_into(&mut self, token: &str, cents: i64) {
        self.now += 200;
        self.trade(token, cents - 1, 5.0, Action::Sell);
    }

    pub(super) fn average(&mut self, seconds: i64, value: f64) {
        self.send(Input::Oracle(OracleMessage::Average {
            time_ms: at(seconds),
            value,
        }));
    }

    pub(super) fn oracle(&mut self, value: f64) {
        self.send(Input::Oracle(OracleMessage::Price {
            time_ms: self.now,
            value,
        }));
    }

    fn winner(&mut self, side: Side) {
        self.send(Input::Winner {
            slug: SLUG.into(),
            side,
        });
    }

    fn account(&self, id: &str) -> &Account {
        self.engine.account(id).unwrap()
    }

    pub(super) fn resting(&self, id: &str) -> Vec<(Side, Action, i64)> {
        let orders = self.engine.orders(id).unwrap();
        orders
            .resting()
            .map(|o| (o.side, o.action, o.cents))
            .collect()
    }

    pub(super) fn events(&mut self, kind: EventKind) -> Vec<Event> {
        let events = self.engine.take_events();
        events.into_iter().filter(|e| e.kind == kind).collect()
    }
}

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-9
}

/// Buys 5 Up at 40 cents with the two-sided strategy.
fn with_five_up() -> Game {
    let mut game = Game::new("two-sided");
    game.now = at(1);
    game.books((40, 45), (55, 60));
    game.sold_into("up", 40);
    game
}

#[test]
fn a_fill_then_a_winning_result_pays_a_dollar_a_share() {
    let mut game = with_five_up();
    let rebate = maker_rebate(0.40, 5.0);
    assert!(near(game.account("two-sided").cash, 298.0 + rebate));
    game.wait_until(at(297));
    assert_eq!(game.engine.awaiting_result(), [SLUG]);
    game.winner(Side::Up);
    let account = game.account("two-sided");
    assert!(near(account.cash, 303.0 + rebate));
    assert!(near(account.profit, 3.0 + rebate));
    assert_eq!((account.won, account.lost, account.trades), (1, 0, 1));
    assert!(game.engine.awaiting_result().is_empty());
    let settled = game.events(EventKind::Settled);
    assert_eq!(settled.len(), 1);
    assert_eq!(settled[0].side, Some(Side::Up));
}

#[test]
fn a_losing_result_loses_what_was_paid() {
    let mut game = with_five_up();
    game.wait_until(at(297));
    game.winner(Side::Down);
    let account = game.account("two-sided");
    assert!(near(account.profit, -2.0 + maker_rebate(0.40, 5.0)));
    assert_eq!((account.won, account.lost), (0, 1));
}

#[test]
fn the_official_average_settles_first_and_a_wrong_guess_is_corrected() {
    let mut game = Game::new("two-sided");
    game.average(0, 60_000.0);
    game.now = at(1);
    game.wait_until(at(1));
    game.books((40, 45), (55, 60));
    game.sold_into("up", 40);
    game.wait_until(at(297));
    game.average(300, 59_000.0);
    game.wait_until(at(304));
    assert_eq!(game.account("two-sided").won, 0);
    assert_eq!(game.account("two-sided").lost, 0);
    game.wait_until(at(305));
    assert_eq!(game.account("two-sided").lost, 1);
    let guess = game.events(EventKind::Settled);
    assert_eq!(guess[0].side, Some(Side::Down));

    let cash = game.account("two-sided").cash;
    game.winner(Side::Up);
    let account = game.account("two-sided");
    assert!(near(account.cash, cash + 5.0));
    assert!(near(account.profit, account.cash - 300.0));
    assert_eq!((account.won, account.lost), (1, 0));
}

#[test]
fn a_confirmed_result_changes_nothing() {
    let mut game = Game::new("two-sided");
    game.average(0, 60_000.0);
    game.wait_until(at(1));
    game.books((40, 45), (55, 60));
    game.sold_into("up", 40);
    game.wait_until(at(297));
    game.average(300, 60_000.0);
    game.wait_until(at(305));
    let cash = game.account("two-sided").cash;
    game.winner(Side::Up);
    assert!(near(game.account("two-sided").cash, cash));
    assert_eq!(game.account("two-sided").won, 1);
}

#[test]
fn pairs_are_merged_and_the_market_is_settled_at_once() {
    let mut game = with_five_up();
    game.sold_into("down", 55);
    game.wait_until(at(297));
    let account = game.account("two-sided");
    let rebates = maker_rebate(0.40, 5.0) + maker_rebate(0.55, 5.0);
    assert!(near(account.profit, 0.25 + rebates));
    assert!(near(account.cash, 300.25 + rebates));
    assert_eq!((account.won, account.lost), (1, 0));
    game.winner(Side::Down);
    assert!(near(game.account("two-sided").cash, 300.25 + rebates));
}

#[test]
fn a_result_that_never_comes_counts_what_is_left_as_lost() {
    let mut game = with_five_up();
    game.wait_until(at(297));
    game.wait_until(at(297 + 3600));
    assert_eq!(game.account("two-sided").lost, 0);
    game.wait_until(at(297 + 3601));
    let account = game.account("two-sided");
    assert_eq!(account.lost, 1);
    assert!(near(account.profit, account.cash - 300.0));
    assert!(game.engine.awaiting_result().is_empty());
    assert_eq!(game.events(EventKind::Settled).len(), 1);
}

#[test]
fn everything_is_cancelled_in_the_last_twelve_seconds() {
    let mut game = Game::new("two-sided");
    game.now = at(100);
    game.books((40, 45), (55, 60));
    game.wait_until(at(287));
    assert_eq!(game.resting("two-sided").len(), 2);
    game.wait_until(at(288));
    assert!(game.resting("two-sided").is_empty());
}

#[test]
fn a_lost_book_cancels_everything_until_a_new_snapshot() {
    let mut game = Game::new("two-sided");
    game.now = at(100);
    game.books((40, 45), (55, 60));
    game.send(Input::Book(ClobMessage::Lost));
    assert!(game.resting("two-sided").is_empty());
    game.wait_until(at(102));
    assert!(game.resting("two-sided").is_empty());
    game.books((40, 45), (55, 60));
    assert_eq!(game.resting("two-sided").len(), 2);
}

#[test]
fn a_change_of_the_book_moves_the_quotes_and_the_queue() {
    let mut game = Game::new("two-sided");
    game.now = at(100);
    game.books((40, 45), (55, 60));
    let ahead = |game: &Game| {
        let orders = game.engine.orders("two-sided").unwrap();
        orders.resting().next().unwrap().ahead
    };
    // 10 shares bid on Up at 40, and 10 asked on Down at 60.
    assert_eq!(ahead(&game), 20.0);
    game.send(Input::Book(ClobMessage::Change {
        token: "down".into(),
        side: Action::Sell,
        price: 0.60,
        shares: 0.0,
    }));
    assert_eq!(ahead(&game), 10.0);
    game.send(Input::Book(ClobMessage::Change {
        token: "up".into(),
        side: Action::Buy,
        price: 0.41,
        shares: 3.0,
    }));
    assert!(game
        .resting("two-sided")
        .contains(&(Side::Up, Action::Buy, 41)));
}

#[test]
fn an_oracle_move_cancels_the_losing_side_of_the_late_favorite() {
    let mut game = Game::new("late-favorite");
    game.now = at(150);
    game.oracle(60_000.0);
    game.books((80, 83), (17, 20));
    game.wait_until(at(150));
    let up_bid = [(Side::Up, Action::Buy, 80)];
    assert_eq!(game.resting("late-favorite"), up_bid);
    game.now += 100;
    game.oracle(59_990.0);
    assert!(game.resting("late-favorite").is_empty());
    game.wait_until(at(150) + 400);
    assert!(game.resting("late-favorite").is_empty());
    game.wait_until(at(151));
    assert_eq!(game.resting("late-favorite"), up_bid);
}

#[test]
fn a_binance_fall_pulls_the_up_bid_for_a_while() {
    let mut game = Game::new("follow-binance");
    game.now = at(100);
    game.send(Input::Binance(60_000.0));
    game.books((40, 45), (55, 60));
    game.now += 500;
    game.send(Input::Binance(59_960.0));
    assert_eq!(
        game.resting("follow-binance"),
        [(Side::Down, Action::Buy, 55)]
    );
    game.wait_until(at(101));
    assert_eq!(game.resting("follow-binance").len(), 1);
    game.wait_until(at(103));
    assert_eq!(game.resting("follow-binance").len(), 2);
}

#[test]
fn pairs_are_split_once_in_the_first_minute_and_offered() {
    let mut game = Game::new("split-pairs");
    game.now = at(10);
    game.books((40, 45), (55, 60));
    game.wait_until(at(11));
    assert_eq!(game.account("split-pairs").cash, 200.0);
    assert_eq!(game.engine.hand("split-pairs").unwrap().shares, [100.0; 2]);
    assert_eq!(
        game.resting("split-pairs"),
        [(Side::Up, Action::Sell, 45), (Side::Down, Action::Sell, 60)]
    );
    game.wait_until(at(12));
    assert_eq!(game.account("split-pairs").cash, 200.0);
}

#[test]
fn there_is_no_split_after_the_first_minute() {
    let mut game = Game::new("split-pairs");
    game.now = at(61);
    game.books((40, 45), (55, 60));
    game.wait_until(at(62));
    assert_eq!(game.account("split-pairs").cash, 300.0);
}

#[test]
fn a_sale_of_split_shares_earns_the_price_and_the_rebate() {
    let mut game = Game::new("split-pairs");
    game.now = at(10);
    game.books((40, 45), (55, 60));
    game.wait_until(at(11));
    game.now += 200;
    game.trade("up", 46, 5.0, Action::Buy);
    let account = game.account("split-pairs");
    let rebate = maker_rebate(0.45, 5.0);
    assert!(near(account.cash, 200.0 + 2.25 + rebate));
    assert!(near(account.profit, -0.25 + rebate));
    assert_eq!(account.trades, 1);
}

#[test]
fn the_taker_exit_sells_at_once_and_pays_the_fee() {
    let mut game = Game::new("taker-exit");
    game.now = at(100);
    // Three fills of 5 on Up, each after a new book brings a new bid.
    for _ in 0..3 {
        game.books((40, 45), (55, 60));
        game.sold_into("up", 40);
        game.now += 1000;
    }
    assert_eq!(game.engine.hand("taker-exit").unwrap().shares, [15.0, 0.0]);
    game.now = at(241);
    game.books((38, 45), (55, 60));
    let account = game.account("taker-exit");
    assert!(near(account.fees, updown_core::rules::taker_fee(0.38, 5.0)));
    assert_eq!(game.engine.hand("taker-exit").unwrap().shares, [10.0, 0.0]);
    // Only once for each side and market.
    game.wait_until(at(243));
    assert_eq!(game.engine.hand("taker-exit").unwrap().shares, [10.0, 0.0]);
}

#[test]
fn an_order_that_crosses_on_arrival_is_refused_and_written() {
    let mut game = Game::new("two-sided");
    game.now = at(100);
    game.books((40, 45), (55, 60));
    game.now += 200;
    game.books((38, 40), (55, 60));
    let refused = game.events(EventKind::Refused);
    assert_eq!(refused.len(), 1);
    assert_eq!(refused[0].side, Some(Side::Up));
    assert_eq!(refused[0].delay, Some(200));
}

#[test]
fn running_out_of_money_is_written_once_a_market() {
    let mut game = Game::new("two-sided");
    game.engine.players[0].account.cash = 1.0;
    game.now = at(100);
    for _ in 0..3 {
        game.books((40, 45), (55, 60));
        game.sold_into("up", 40);
        game.now += 1000;
    }
    assert_eq!(game.account("two-sided").trades, 0);
    let refused = game.events(EventKind::Refused);
    assert_eq!(refused.len(), 1);
    assert_eq!(refused[0].text.as_deref(), Some("Not enough money"));
}

#[test]
fn stopping_cancels_and_says_why() {
    let mut game = Game::new("two-sided");
    game.now = at(100);
    game.books((40, 45), (55, 60));
    game.engine.take_events();
    game.engine.stop(at(101), "stop file");
    let events = game.engine.take_events();
    let kinds: Vec<EventKind> = events.iter().map(|e| e.kind).collect();
    assert_eq!(
        kinds,
        [EventKind::Cancel, EventKind::Cancel, EventKind::Stopped]
    );
    let state = game.engine.state(at(0), Status::Stopped, Some("stop file"));
    assert!(state.strategies[0].orders.is_empty());
}

use super::*;
use crate::exchange::OpenInfo;
use crate::gate::{Limits, Size};
use crate::ledger::Ledger;

const NOON: i64 = 1_767_268_800_000;
const FRESH: Freshness = Freshness {
    book_age_ms: 0,
    account: true,
};

fn desk() -> Desk {
    let limits = Limits {
        max_order: Some(10.0),
        max_market: Some(10.0),
        max_day: Some(20.0),
        max_loss: Some(20.0),
    };
    Desk::new(Gate::new(limits, Ledger::default(), None, 5_000))
}

fn intent(action: Action, kind: Kind, cents: i64, size: Size) -> Intent {
    Intent {
        market: "m".into(),
        ends: NOON / 1000 + 300,
        token: "up".into(),
        side: Side::Up,
        action,
        kind,
        cents,
        size,
    }
}

/// A waiting purchase of 10 shares at 40 cents: 4 dollars.
fn bid() -> Intent {
    intent(Action::Buy, Kind::Rest, 40, Size::Shares(10.0))
}

fn accepted(id: &str) -> Placed {
    Placed::Accepted {
        id: id.into(),
        shares: 0.0,
        money: 0.0,
    }
}

fn send(desk: &mut Desk, intent: Intent) -> u64 {
    desk.submit(intent, FRESH, NOON).unwrap().number()
}

/// A waiting order that the exchange accepted.
fn live(desk: &mut Desk, id: &str, intent: Intent) {
    let number = send(desk, intent);
    desk.placed(number, accepted(id), NOON);
}

fn trade(id: &str, order: &str, shares: f64) -> Execution {
    Execution {
        trade: id.into(),
        order: order.into(),
        token: "up".into(),
        action: Action::Buy,
        price: 0.40,
        shares,
        time_ms: NOON + 100,
        failed: false,
    }
}

fn open(id: &str, matched: f64) -> OpenInfo {
    OpenInfo {
        id: id.into(),
        token: "up".into(),
        action: Action::Buy,
        cents: 40,
        shares: 10.0,
        matched,
    }
}

fn spent(desk: &Desk) -> f64 {
    desk.gate.ledger().spent
}

fn held(desk: &Desk) -> f64 {
    desk.gate.ledger().held("up")
}

#[test]
fn an_order_without_an_answer_stays_counted_as_sent() {
    let mut desk = desk();
    let number = send(&mut desk, bid());
    desk.placed(number, Placed::Unknown("timeout".into()), NOON);
    assert_eq!(spent(&desk), 4.0);
    // It still occupies its place: nothing else is sent for this side.
    assert_eq!(
        desk.working("up", Action::Buy).map(|o| o.state),
        Some(State::Unknown)
    );
}

#[test]
fn an_unknown_order_is_found_among_the_open_orders() {
    let mut desk = desk();
    let number = send(&mut desk, bid());
    desk.placed(number, Placed::Unknown("timeout".into()), NOON);
    let account = Account {
        open: vec![open("x1", 2.0)],
        ..Account::default()
    };
    let leftovers = desk.synced(NOON + 3_000, account, NOON + 3_000);
    assert_eq!(leftovers, Leftovers::default());
    assert_eq!(held(&desk), 2.0);
    assert_eq!(desk.cancel(NOON + 3_000, |_| true), ["x1"]);
}

#[test]
fn an_unknown_order_is_found_among_the_trades() {
    let mut desk = desk();
    let take = intent(Action::Buy, Kind::Take, 40, Size::Dollars(2.0));
    let number = send(&mut desk, take);
    desk.placed(number, Placed::Unknown("timeout".into()), NOON);
    let account = Account {
        executions: vec![trade("t1", "x1", 4.0)],
        ..Account::default()
    };
    desk.synced(NOON + 3_000, account, NOON + 3_000);
    assert_eq!(held(&desk), 4.0);
    assert!(desk.working("up", Action::Buy).is_none());
    // 4 shares at 40 cents and their fee; the rest of the 2 dollars is free again.
    assert!((spent(&desk) - (1.6 + 0.07 * 4.0 * 0.4 * 0.6)).abs() < 1e-9);
}

#[test]
fn an_unknown_order_is_given_up_only_after_the_exchange_stays_silent() {
    let mut desk = desk();
    let number = send(&mut desk, bid());
    desk.placed(number, Placed::Unknown("timeout".into()), NOON);
    let early = desk.synced(NOON + 5_000, Account::default(), NOON + 5_000);
    assert_eq!((early.tokens.len(), spent(&desk)), (0, 4.0));
    let late = desk.synced(NOON + UNKNOWN_WAIT_MS, Account::default(), NOON + 11_000);
    // Cancelling the token also reaches the order, should it still arrive.
    assert_eq!(late.tokens, ["up"]);
    assert_eq!(spent(&desk), 0.0);
}

#[test]
fn an_order_is_over_only_when_the_exchange_says_it_cancelled_it() {
    let mut desk = desk();
    live(&mut desk, "x1", bid());
    let asked = desk.cancel(NOON, |_| true);
    // An error that speaks of cancellation is still an error.
    desk.cancelled(&asked, Err("the order was not cancelled".into()), NOON);
    assert_eq!((spent(&desk), desk.ids()), (4.0, vec!["x1".to_string()]));
    assert!(desk.cancel(NOON + 10, |_| true).is_empty());

    let asked = desk.cancel(NOON + RETRY_MS, |_| true);
    let refused = Cancelled {
        done: Vec::new(),
        failed: vec!["x1".into()],
    };
    desk.cancelled(&asked, Ok(refused), NOON + RETRY_MS);
    assert_eq!(spent(&desk), 4.0);

    let asked = desk.cancel(NOON + 2 * RETRY_MS, |_| true);
    let done = Cancelled {
        done: asked.clone(),
        failed: Vec::new(),
    };
    desk.cancelled(&asked, Ok(done), NOON + 2 * RETRY_MS);
    assert_eq!(spent(&desk), 0.0);
    assert!(desk.ids().is_empty());
}

#[test]
fn a_cancellation_of_several_orders_keeps_those_that_failed() {
    let mut desk = desk();
    live(&mut desk, "x1", bid());
    live(&mut desk, "x2", bid());
    let asked = desk.cancel(NOON, |_| true);
    let answer = Cancelled {
        done: vec!["x1".into()],
        failed: vec!["x2".into()],
    };
    desk.cancelled(&asked, Ok(answer), NOON);
    assert_eq!(desk.ids(), ["x2"]);
    assert_eq!(spent(&desk), 4.0);
}

#[test]
fn a_trade_counts_once_however_it_is_reported() {
    let mut desk = desk();
    let number = send(&mut desk, bid());
    // Announced before the answer to the order.
    desk.execution(trade("t1", "x1", 3.0), NOON);
    assert_eq!(held(&desk), 0.0);
    desk.placed(number, accepted("x1"), NOON);
    assert_eq!(held(&desk), 3.0);
    // Again after a reconnection, then by the account.
    desk.execution(trade("t1", "x1", 3.0), NOON);
    let account = Account {
        open: vec![open("x1", 3.0)],
        executions: vec![trade("t1", "x1", 3.0)],
        ..Account::default()
    };
    desk.synced(NOON + 3_000, account, NOON + 3_000);
    assert_eq!((held(&desk), spent(&desk)), (3.0, 4.0));
    assert_eq!(desk.counts.trades, 1);
}

#[test]
fn a_fill_told_only_by_the_order_is_counted_and_not_doubled_later() {
    let mut desk = desk();
    live(&mut desk, "x1", bid());
    let account = Account {
        closed: vec![("x1".into(), 10.0)],
        ..Account::default()
    };
    desk.synced(NOON + 3_000, account, NOON + 3_000);
    assert_eq!((held(&desk), spent(&desk)), (10.0, 4.0));
    desk.execution(trade("t1", "x1", 10.0), NOON + 4_000);
    assert_eq!(held(&desk), 10.0);
}

#[test]
fn a_trade_that_fails_is_taken_back() {
    let mut desk = desk();
    live(&mut desk, "x1", bid());
    desk.execution(trade("t1", "x1", 10.0), NOON);
    assert_eq!(held(&desk), 10.0);
    let mut failed = trade("t1", "x1", 10.0);
    failed.failed = true;
    desk.execution(failed.clone(), NOON);
    desk.execution(failed, NOON);
    desk.execution(trade("t1", "x1", 10.0), NOON);
    assert_eq!(held(&desk), 0.0);
    assert_eq!(desk.gate.ledger().loss(), 0.0);
}

#[test]
fn a_fill_after_the_cancellation_is_still_recorded() {
    let mut desk = desk();
    live(&mut desk, "x1", bid());
    let asked = desk.cancel(NOON, |_| true);
    let done = Cancelled {
        done: asked.clone(),
        failed: Vec::new(),
    };
    desk.cancelled(&asked, Ok(done), NOON);
    assert_eq!(spent(&desk), 0.0);
    desk.execution(trade("t1", "x1", 5.0), NOON);
    assert_eq!((held(&desk), spent(&desk)), (5.0, 2.0));
}

#[test]
fn an_order_believed_over_but_still_open_is_cancelled() {
    let mut desk = desk();
    live(&mut desk, "x1", bid());
    desk.gone("x1", NOON);
    let account = Account {
        open: vec![open("x1", 0.0)],
        ..Account::default()
    };
    assert_eq!(
        desk.synced(NOON + 5_000, account, NOON + 5_000).strays,
        ["x1"]
    );
}

#[test]
fn orders_the_program_does_not_know_are_reported() {
    let mut desk = desk();
    let account = Account {
        open: vec![open("stranger", 0.0)],
        ..Account::default()
    };
    let leftovers = desk.synced(NOON, account, NOON);
    assert_eq!(leftovers.strays, ["stranger"]);
}

#[test]
fn a_refusal_is_written_once_and_holds_the_next_order_back() {
    let mut desk = desk();
    for _ in 0..3 {
        let too_big = intent(Action::Buy, Kind::Rest, 40, Size::Shares(100.0));
        assert!(desk.submit(too_big, FRESH, NOON).is_none());
    }
    assert_eq!(desk.take_events().len(), 1);
    let number = send(&mut desk, bid());
    desk.placed(number, Placed::Refused("no".into()), NOON);
    assert_eq!(spent(&desk), 0.0);
    assert!(desk.cooling("up", Action::Buy, NOON + 1));
    assert!(!desk.cooling("up", Action::Buy, NOON + RETRY_MS));
}

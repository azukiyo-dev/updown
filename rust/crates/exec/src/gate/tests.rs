use super::*;

const NOON: i64 = 1_767_268_800_000;
const FRESH: Freshness = Freshness {
    book_age_ms: 0,
    account: true,
};

fn limits(order: f64, market: f64, day: f64, loss: f64) -> Limits {
    Limits {
        max_order: Some(order),
        max_market: Some(market),
        max_day: Some(day),
        max_loss: Some(loss),
    }
}

fn gate(limits: Limits) -> Gate {
    Gate::new(limits, Ledger::default(), None, 5000)
}

fn order(market: &str, action: Action, kind: Kind, cents: i64, size: Size) -> Intent {
    Intent {
        market: market.into(),
        ends: NOON / 1000 + 300,
        token: format!("{market}-up"),
        side: Side::Up,
        action,
        kind,
        cents,
        size,
    }
}

/// A waiting purchase of `shares` at 50 cents.
fn bid(market: &str, shares: f64) -> Intent {
    order(market, Action::Buy, Kind::Rest, 50, Size::Shares(shares))
}

fn file(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("updown-gate-{name}-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("day.json");
    let _ = std::fs::remove_file(&path);
    path
}

#[test]
fn each_limit_refuses_and_nothing_is_made_smaller() {
    let mut gate = gate(limits(5.0, 8.0, 12.0, 100.0));
    let ask = |gate: &mut Gate, intent| gate.approve(intent, FRESH, NOON);

    assert_eq!(
        ask(&mut gate, bid("a", 10.2)).unwrap_err(),
        Refusal::OrderLimit
    );
    assert_eq!(gate.ledger().spent, 0.0);

    let first = ask(&mut gate, bid("a", 10.0)).unwrap();
    assert_eq!(first.intent().size, Size::Shares(10.0));
    assert_eq!(
        ask(&mut gate, bid("a", 7.0)).unwrap_err(),
        Refusal::MarketLimit
    );
    ask(&mut gate, bid("b", 10.0)).unwrap();
    assert_eq!(
        ask(&mut gate, bid("c", 6.0)).unwrap_err(),
        Refusal::DayLimit
    );
    ask(&mut gate, bid("c", 4.0)).unwrap();
    assert_eq!(gate.ledger().spent, 12.0);
    assert_eq!(gate.largest_order(), 5.0);
}

#[test]
fn a_purchase_that_takes_counts_its_fee() {
    let mut gate = gate(limits(1.10, 10.0, 10.0, 10.0));
    let take = |dollars| order("a", Action::Buy, Kind::Take, 40, Size::Dollars(dollars));
    assert_eq!(
        gate.approve(take(1.10), FRESH, NOON).unwrap_err(),
        Refusal::OrderLimit
    );
    gate.approve(take(1.0), FRESH, NOON).unwrap();
    assert!((gate.ledger().spent - 1.07).abs() < 1e-9);
}

#[test]
fn money_that_was_not_used_is_given_back() {
    let mut gate = gate(limits(5.0, 5.0, 5.0, 100.0));
    let approved = gate.approve(bid("a", 10.0), FRESH, NOON).unwrap();
    assert!(gate.approve(bid("a", 10.0), FRESH, NOON).is_err());
    gate.release("a", approved.intent().cost(), "a-up", 0.0);
    assert_eq!(gate.ledger().spent, 0.0);
    gate.approve(bid("a", 10.0), FRESH, NOON).unwrap();
}

#[test]
fn only_held_shares_can_be_sold_once() {
    let mut gate = gate(limits(5.0, 50.0, 50.0, 50.0));
    let sale = |shares| order("a", Action::Sell, Kind::Rest, 60, Size::Shares(shares));
    assert_eq!(
        gate.approve(sale(5.0), FRESH, NOON).unwrap_err(),
        Refusal::NotHeld
    );
    gate.bought(&bid("a", 8.0), 8.0, 4.0, 0.0, 0.0);
    gate.approve(sale(5.0), FRESH, NOON).unwrap();
    assert_eq!(
        gate.approve(sale(5.0), FRESH, NOON).unwrap_err(),
        Refusal::NotHeld
    );
    // Selling spends nothing, so it passes even above the limit per order.
    gate.bought(&bid("a", 100.0), 100.0, 50.0, 0.0, 0.0);
    gate.approve(sale(90.0), FRESH, NOON).unwrap();
}

#[test]
fn old_data_and_impossible_orders_are_refused() {
    let mut gate = gate(limits(5.0, 5.0, 5.0, 5.0));
    let old = Freshness {
        book_age_ms: 5001,
        account: true,
    };
    let blind = Freshness {
        book_age_ms: 0,
        account: false,
    };
    for fresh in [old, blind] {
        assert_eq!(
            gate.approve(bid("a", 5.0), fresh, NOON).unwrap_err(),
            Refusal::Stale
        );
    }
    for bad in [
        order("a", Action::Buy, Kind::Rest, 0, Size::Shares(5.0)),
        order("a", Action::Buy, Kind::Rest, 100, Size::Shares(5.0)),
        order("a", Action::Buy, Kind::Rest, 50, Size::Shares(f64::NAN)),
        order("a", Action::Buy, Kind::Rest, 50, Size::Shares(-5.0)),
        order("a", Action::Buy, Kind::Rest, 50, Size::Dollars(2.0)),
    ] {
        assert_eq!(
            gate.approve(bad, FRESH, NOON).unwrap_err(),
            Refusal::Invalid
        );
    }
}

#[test]
fn the_loss_of_the_day_stops_everything() {
    let mut gate = gate(limits(5.0, 50.0, 50.0, 3.0));
    gate.bought(&bid("a", 10.0), 10.0, 5.0, 0.0, 0.0);
    assert!(!gate.over_loss());
    gate.mark("a-up", 0.20);
    assert!(gate.over_loss());
    assert_eq!(
        gate.approve(bid("b", 1.0), FRESH, NOON).unwrap_err(),
        Refusal::LossLimit
    );
    gate.settle("a", Some(Side::Down));
    assert_eq!(gate.ledger().loss(), 5.0);
    assert!(gate.over_loss());
}

#[test]
fn a_restart_remembers_the_spending_and_the_loss() {
    let path = file("restart");
    let limits = limits(5.0, 50.0, 8.0, 3.0);
    let mut first = Gate::new(limits, Ledger::default(), Some(path.clone()), 5000);
    first.approve(bid("a", 10.0), FRESH, NOON).unwrap();
    // The program dies here: the order was counted before it could be sent.
    let again = Ledger::load(&path).unwrap();
    let mut second = Gate::new(limits, again, Some(path.clone()), 5000);
    assert_eq!(
        second.approve(bid("b", 10.0), FRESH, NOON).unwrap_err(),
        Refusal::DayLimit
    );
    assert_eq!(second.ledger().spent, 5.0);

    // A loss is read back too.
    second.bought(&bid("b", 4.0), 4.0, 2.0, 0.0, 0.0);
    second.settle("b", Some(Side::Down));
    second.mark("a-up", 0.0);
    second.adopt(&bid("c", 4.0), 4.0, 0.5);
    second.settle("c", Some(Side::Down));
    let third = Gate::new(limits, Ledger::load(&path).unwrap(), Some(path), 5000);
    assert!(third.over_loss());
}

#[test]
fn nothing_is_approved_when_the_spending_cannot_be_written() {
    let nowhere = std::env::temp_dir().join("updown-no-such-folder/sub/day.json");
    let mut gate = Gate::new(
        limits(5.0, 5.0, 5.0, 5.0),
        Ledger::default(),
        Some(nowhere),
        5000,
    );
    assert_eq!(
        gate.approve(bid("a", 5.0), FRESH, NOON).unwrap_err(),
        Refusal::NotRecorded
    );
    assert_eq!(gate.ledger().spent, 0.0);
}

#[test]
fn a_new_day_gives_the_room_back() {
    let mut gate = gate(limits(5.0, 50.0, 5.0, 5.0));
    let approved = gate.approve(bid("a", 10.0), FRESH, NOON).unwrap();
    gate.bought(approved.intent(), 10.0, 5.0, 0.0, 5.0);
    assert!(gate.approve(bid("b", 10.0), FRESH, NOON).is_err());
    gate.approve(bid("b", 10.0), FRESH, NOON + 86_400_000)
        .unwrap();
}

#[test]
fn after_stop_nothing_is_approved() {
    let mut gate = gate(Limits::default());
    gate.stop();
    assert_eq!(
        gate.approve(bid("a", 5.0), FRESH, NOON).unwrap_err(),
        Refusal::Stopped
    );
}

#[test]
fn pairs_merge_into_dollars_and_a_closed_market_pays_the_winner() {
    let mut gate = gate(Limits::default());
    let down = Intent {
        token: "a-down".into(),
        side: Side::Down,
        ..bid("a", 10.0)
    };
    gate.bought(&bid("a", 10.0), 10.0, 4.0, 0.0, 0.0);
    gate.bought(&down, 6.0, 3.0, 0.0, 0.0);
    assert_eq!(gate.merge("a", 100.0), 6.0);
    assert_eq!(gate.ledger().received, 6.0);
    // 4 Up shares are left and Up wins: paid 7, got 6 and 4.
    assert!((gate.settle("a", Some(Side::Up)).unwrap() - 3.0).abs() < 1e-9);
    assert_eq!(gate.settle("a", Some(Side::Up)), None);
}

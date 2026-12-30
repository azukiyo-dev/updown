use updown_core::clock::now_ms;

use super::*;
use crate::gate::{Freshness, Gate, Limits};
use crate::ledger::Ledger;

fn approved(action: Action, kind: Kind, cents: i64, size: Size) -> Approved {
    let mut gate = Gate::new(Limits::default(), Ledger::default(), None, 5_000);
    if action == Action::Sell {
        let held = intent(Action::Buy, kind, cents, size);
        gate.bought(&held, 100.0, 40.0, 0.0, 0.0);
    }
    let fresh = Freshness {
        book_age_ms: 0,
        account: true,
    };
    gate.approve(intent(action, kind, cents, size), fresh, now_ms())
        .unwrap()
}

fn intent(action: Action, kind: Kind, cents: i64, size: Size) -> Intent {
    Intent {
        market: "m".into(),
        ends: now_ms() / 1000 + 300,
        token: "up".into(),
        side: Side::Up,
        action,
        kind,
        cents,
        size,
    }
}

fn snapshot(token: &str) -> ClobMessage {
    ClobMessage::Snapshot {
        token: token.into(),
        bids: vec![(0.40, 30.0), (0.39, 50.0)],
        asks: vec![(0.42, 3.0), (0.43, 10.0)],
    }
}

fn paper() -> Paper {
    let paper = Paper::default();
    paper.prepare(&Market {
        slug: "m".into(),
        asset: "btc".into(),
        minutes: 5,
        start: 0,
        up_token: "up".into(),
        down_token: "down".into(),
        condition_id: String::new(),
    });
    paper.market_data(&snapshot("up"), now_ms());
    paper
}

fn sale(shares: f64, price: f64, at: i64) -> ClobMessage {
    ClobMessage::Trade {
        token: "up".into(),
        price,
        shares,
        taker: Action::Sell,
        time_ms: at,
    }
}

async fn take(paper: &Paper, action: Action, cents: i64, size: Size) -> (f64, f64) {
    match paper.place(approved(action, Kind::Take, cents, size)).await {
        Placed::Accepted { shares, money, .. } => (shares, money),
        other => panic!("{other:?}"),
    }
}

#[tokio::test]
async fn an_order_that_takes_walks_the_book_up_to_its_price() {
    let paper = paper();
    let (shares, money) = take(&paper, Action::Buy, 43, Size::Dollars(3.0)).await;
    assert!((money - 3.0).abs() < 1e-9);
    assert!((shares - (3.0 + (3.0 - 3.0 * 0.42) / 0.43)).abs() < 1e-9);
    // What was taken a moment ago is not offered again.
    let (again, _) = take(&paper, Action::Buy, 43, Size::Shares(100.0)).await;
    assert!((again - (13.0 - shares)).abs() < 1e-9);
    assert_eq!(
        take(&paper, Action::Buy, 41, Size::Dollars(1.0)).await.0,
        0.0
    );
    let (sold, got) = take(&paper, Action::Sell, 40, Size::Shares(10.0)).await;
    assert_eq!((sold, got), (10.0, 4.0));
}

#[tokio::test]
async fn a_waiting_order_fills_after_the_shares_in_front() {
    let paper = paper();
    let order = approved(Action::Buy, Kind::Rest, 40, Size::Shares(5.0));
    let Placed::Accepted { id, .. } = paper.place(order).await else {
        panic!("refused");
    };
    let later = now_ms() + 1_000;
    // 30 shares were already waiting.
    assert!(paper
        .market_data(&sale(28.0, 0.40, later), later)
        .is_empty());
    let news = paper.market_data(&sale(5.0, 0.40, later), later);
    let [News::Execution(fill)] = news.as_slice() else {
        panic!("{news:?}");
    };
    assert_eq!(
        (fill.order.as_str(), fill.shares, fill.price),
        (id.as_str(), 3.0, 0.40)
    );
}

#[tokio::test]
async fn a_waiting_order_that_would_take_is_refused() {
    let paper = paper();
    let crossing = approved(Action::Buy, Kind::Rest, 42, Size::Shares(5.0));
    assert!(matches!(paper.place(crossing).await, Placed::Refused(_)));
}

#[tokio::test]
async fn a_cancelled_order_is_not_filled_any_more() {
    let paper = paper();
    let order = approved(Action::Buy, Kind::Rest, 40, Size::Shares(5.0));
    let Placed::Accepted { id, .. } = paper.place(order).await else {
        panic!("refused");
    };
    let done = paper.cancel(vec![id.clone()]).await.unwrap().done;
    assert_eq!(done, [id]);
    let later = now_ms() + 1_000;
    assert!(paper
        .market_data(&sale(100.0, 0.39, later), later)
        .is_empty());
}

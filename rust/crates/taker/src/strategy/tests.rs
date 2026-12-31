use std::sync::Arc;

use updown_core::book::Book;
use updown_core::runfiles::Status;
use updown_exec::engine::{Config, Engine};
use updown_exec::fake::Fake;
use updown_exec::gate::{Gate, Kind, Limits};
use updown_exec::ledger::Ledger;

use super::*;

/// The market runs from `START` to `START + 300`, in seconds.
const START: i64 = 1_767_268_800;
/// 100 seconds before the end.
const NOW: i64 = (START + 200) * 1000;

fn market() -> Market {
    Market {
        slug: "m".into(),
        asset: "btc".into(),
        minutes: 5,
        start: START,
        up_token: "1".into(),
        down_token: "2".into(),
        condition_id: String::new(),
    }
}

/// Everything known before a jump: the oracle, the price to beat, the book and both
/// Binance prices.
fn history() -> Vec<Input<Data>> {
    let mut inputs = vec![
        Input::Market(market()),
        Input::Oracle(OracleMessage::Average {
            time_ms: START * 1000,
            value: 100_100.0,
        }),
    ];
    for second in START - 760..=START + 200 {
        inputs.push(Input::Oracle(OracleMessage::Price {
            time_ms: second * 1000,
            value: 100_000.0 + (second % 7) as f64,
        }));
        inputs.push(Input::Extra(Data::Spot {
            time_ms: second * 1000,
            price: 100_000.0 + (second % 7) as f64,
        }));
    }
    inputs.push(Input::Extra(Data::Book(BookEvent::Photo {
        side: Side::Up,
        time_s: (START + 199) as f64,
        bids: vec![(0.45, 40.0)],
        asks: vec![(0.47, 20.0)],
    })));
    inputs.push(trade(NOW - 200, 100_000.0));
    inputs
}

fn trade(time_ms: i64, price: f64) -> Input<Data> {
    Input::Extra(Data::Futures {
        time_ms,
        price,
        size: 0.5,
    })
}

struct Table {
    taker: Taker,
    market: Market,
    books: [Book; 2],
    held: [(f64, f64); 2],
    buying: [bool; 2],
}

impl Table {
    fn new(exit: Exit) -> Table {
        let mut table = Table {
            taker: Taker::new(Model::always(0.10), exit),
            market: market(),
            books: Default::default(),
            held: [(0.0, 0.0); 2],
            buying: [false; 2],
        };
        for input in history() {
            assert!(table.hears(input, NOW - 200).is_empty());
        }
        table
    }

    fn hears(&mut self, input: Input<Data>, now_ms: i64) -> Vec<Wish> {
        let view = View {
            now_ms,
            market: &self.market,
            books: &self.books,
            held: self.held,
            buying: self.buying,
            at_risk: 0.0,
            can_merge: true,
        };
        let mut wishes = Vec::new();
        self.taker
            .on_input(&input, Some(&view), now_ms, &mut wishes);
        wishes
    }
}

fn buy_up() -> Wish {
    Wish::Take {
        side: Side::Up,
        action: Action::Buy,
        cents: 49,
        size: Size::Dollars(1.10),
    }
}

#[test]
fn a_jump_the_model_likes_is_bought_once_it_is_not_in_flight() {
    let mut table = Table::new(Exit::Hold);
    assert_eq!(table.hears(trade(NOW, 100_030.0), NOW), [buy_up()]);
    table.buying = [true, false];
    assert!(table.hears(trade(NOW + 50, 100_040.0), NOW + 50).is_empty());
}

#[test]
fn a_side_paid_more_than_it_is_worth_is_sold() {
    let mut table = Table::new(Exit::Overvalued);
    table.held = [(2.0, 0.94), (0.0, 0.0)];
    // The price to beat is far above: Up is worth about nothing, and bid 45.
    assert!(table.hears(Input::Tick, NOW).is_empty());
    let sale = Wish::Take {
        side: Side::Up,
        action: Action::Sell,
        cents: 14,
        size: Size::Shares(2.0),
    };
    assert_eq!(table.hears(Input::Tick, NOW + 2_100), [sale]);
    // Not sent again at once, then offered again while the shares are still there.
    assert!(table.hears(Input::Tick, NOW + 2_200).is_empty());
    assert_eq!(table.hears(Input::Tick, NOW + 3_100), [sale]);
    // Nothing new in the last seconds.
    assert!(table.hears(Input::Tick, (START + 297) * 1000).is_empty());
}

#[test]
fn hold_keeps_everything() {
    let mut table = Table::new(Exit::Hold);
    table.held = [(2.0, 0.94), (0.0, 0.0)];
    assert!(table.hears(Input::Tick, NOW).is_empty());
    assert!(table.hears(Input::Tick, NOW + 10_000).is_empty());
}

#[test]
fn a_lost_socket_forgets_the_book() {
    let mut table = Table::new(Exit::Hold);
    table.hears(Input::Book(ClobMessage::Lost), NOW - 100);
    assert!(table.hears(trade(NOW, 100_030.0), NOW).is_empty());
}

#[tokio::test]
async fn an_order_goes_through_the_limits_to_the_exchange() {
    let exchange = Fake::default();
    let limits = Limits {
        max_order: Some(2.0),
        max_market: Some(5.0),
        max_day: Some(10.0),
        max_loss: Some(5.0),
    };
    let gate = Gate::new(limits, Ledger::default(), None, 3_000);
    let taker = Taker::new(Model::always(0.10), Exit::Hold);
    let config = Config {
        paper: false,
        sync_every_ms: None,
    };
    let (mut engine, _replies) = Engine::new(taker, Arc::new(exchange.clone()), gate, config, NOW);
    for input in history() {
        engine.handle(input, NOW - 200);
    }
    // The engine reads the books from the messages all bots share.
    for token in ["1", "2"] {
        let snapshot = ClobMessage::Snapshot {
            token: token.into(),
            bids: vec![(0.45, 40.0)],
            asks: vec![(0.47, 20.0)],
        };
        engine.handle(Input::Book(snapshot), NOW - 100);
    }
    engine.handle(trade(NOW, 100_030.0), NOW);
    let feeds = engine.state("taker", Status::Running, None, NOW).feeds;
    assert_eq!((feeds["futures"], feeds["binance"]), (0, 200));
    // A second jump while the first order has no answer: nothing more is sent.
    engine.handle(trade(NOW + 50, 100_040.0), NOW + 50);
    tokio::task::yield_now().await;
    let sent = &exchange.script().sent;
    assert_eq!(sent.len(), 1);
    assert_eq!((sent[0].kind, sent[0].cents), (Kind::Take, 49));
    assert_eq!(sent[0].size, Size::Dollars(1.10));
}

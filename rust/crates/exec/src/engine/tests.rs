use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::Map;
use tokio::sync::mpsc::unbounded_channel;
use updown_core::clock::now_ms;
use updown_core::market::window_start;
use updown_core::runfiles::{Run, Status, StrategyKind};

use super::*;
use crate::desk::UNKNOWN_WAIT_MS;
use crate::exchange::{OpenInfo, Placed};
use crate::fake::Fake;
use crate::gate::Limits;
use crate::ledger::Ledger;
use crate::runner::Running;
use crate::strategy::About;

mod pairs;

/// Wishes repeated at every tick and every book message.
#[derive(Default)]
struct Plan {
    wishes: Vec<Wish>,
    panic: bool,
}

#[derive(Clone)]
struct Scripted {
    plan: Arc<Mutex<Plan>>,
    rests: bool,
}

impl Scripted {
    fn new(rests: bool) -> Scripted {
        Scripted {
            plan: Arc::default(),
            rests,
        }
    }

    fn wish(&self, wishes: &[Wish]) {
        self.plan.lock().unwrap().wishes = wishes.to_vec();
    }
}

impl Strategy for Scripted {
    type Extra = ();

    fn about(&self) -> About {
        About {
            id: "scripted".into(),
            name: "Scripted".into(),
            about: "Does what the test says.".into(),
            kind: StrategyKind::Making,
            settings: Map::new(),
        }
    }

    fn rests(&self) -> bool {
        self.rests
    }

    fn on_input(&mut self, input: &Input<()>, view: Option<&View>, _: i64, out: &mut Vec<Wish>) {
        let plan = self.plan.lock().unwrap_or_else(|e| e.into_inner());
        if view.is_none() || !matches!(input, Input::Tick | Input::Book(_)) {
            return;
        }
        assert!(!plan.panic, "the strategy broke");
        out.extend(plan.wishes.iter().copied());
    }
}

/// Buy 10 Up shares at 40 cents: 4 dollars.
const BID: Wish = Wish::Rest {
    side: Side::Up,
    action: Action::Buy,
    order: Some((40, 10.0)),
};

struct Bench {
    engine: Engine<Scripted, Fake>,
    replies: UnboundedReceiver<Reply>,
    fake: Fake,
    plan: Scripted,
    now: i64,
}

/// Just after a market opened, so that a test can go forward and stay in it.
fn opening() -> i64 {
    window_start(now_ms() / 1000, 5) * 1000 + 1_000
}

fn market(now: i64) -> Market {
    let start = window_start(now / 1000, 5);
    Market {
        slug: format!("btc-updown-5m-{start}"),
        asset: "btc".into(),
        minutes: 5,
        start,
        up_token: "1".into(),
        down_token: "2".into(),
        condition_id: String::new(),
    }
}

fn book(token: &str, bid: f64, ask: f64) -> Input<()> {
    Input::Book(ClobMessage::Snapshot {
        token: token.into(),
        bids: vec![(bid, 100.0)],
        asks: vec![(ask, 100.0)],
    })
}

fn limits() -> Limits {
    Limits {
        max_order: Some(5.0),
        max_market: Some(20.0),
        max_day: Some(20.0),
        max_loss: Some(5.0),
    }
}

impl Bench {
    fn with(rests: bool, gate: Gate) -> Bench {
        let now = opening();
        let fake = Fake::default();
        let plan = Scripted::new(rests);
        let config = Config {
            paper: false,
            sync_every_ms: Some(3_000),
        };
        let (engine, replies) =
            Engine::new(plan.clone(), Arc::new(fake.clone()), gate, config, now);
        Bench {
            engine,
            replies,
            fake,
            plan,
            now,
        }
    }

    fn new(rests: bool) -> Bench {
        Bench::with(rests, Gate::new(limits(), Ledger::default(), None, 20_000))
    }

    /// Processes every answer that is on its way.
    async fn settle(&mut self) {
        while self.engine.in_flight() > 0 {
            let reply = self.replies.recv().await.unwrap();
            self.engine.reply(reply, self.now);
        }
    }

    async fn feed(&mut self, input: Input<()>) {
        self.engine.handle(input, self.now);
        self.settle().await;
    }

    async fn after(&mut self, ms: i64) {
        self.now += ms;
        self.feed(Input::Tick).await;
    }

    /// The market, its books and a first answer about the account.
    async fn open(&mut self) {
        self.feed(Input::Market(market(self.now))).await;
        self.feed(Input::Tick).await;
        self.feed(book("1", 0.45, 0.47)).await;
        self.feed(book("2", 0.53, 0.55)).await;
    }

    fn sent(&self) -> usize {
        self.fake.script().sent.len()
    }

    fn resting(&self) -> Vec<i64> {
        self.fake.script().open.iter().map(|o| o.cents).collect()
    }
}

#[tokio::test]
async fn an_order_over_a_limit_never_reaches_the_exchange() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[Wish::Rest {
        side: Side::Up,
        action: Action::Buy,
        order: Some((40, 100.0)),
    }]);
    bench.open().await;
    bench.after(100).await;
    assert_eq!(bench.sent(), 0);
    let events = bench.engine.take_events();
    assert_eq!(events.len(), 1);
    assert_eq!(events[0].kind, EventKind::Refused);
}

#[tokio::test]
async fn one_order_waits_at_a_time_and_the_old_one_goes_first() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    bench.after(100).await;
    assert_eq!((bench.sent(), bench.resting()), (1, vec![40]));

    bench.plan.wish(&[Wish::Rest {
        side: Side::Up,
        action: Action::Buy,
        order: Some((41, 10.0)),
    }]);
    bench.after(100).await;
    assert_eq!((bench.sent(), bench.resting()), (2, vec![41]));
    assert_eq!(bench.fake.script().cancels, [vec!["order-1".to_string()]]);
    assert!((bench.engine.desk.gate.ledger().spent - 4.1).abs() < 1e-9);
}

#[tokio::test]
async fn nothing_replaces_an_order_until_its_cancellation_is_confirmed() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    bench.fake.script().broken_cancels = 1;
    bench.plan.wish(&[Wish::Rest {
        side: Side::Up,
        action: Action::Buy,
        order: Some((41, 10.0)),
    }]);
    bench.after(100).await;
    assert_eq!((bench.sent(), bench.resting()), (1, vec![40]));
    bench.after(1_100).await;
    assert_eq!((bench.sent(), bench.resting()), (2, vec![41]));
}

#[tokio::test]
async fn an_order_without_an_answer_is_not_sent_again() {
    let mut bench = Bench::new(true);
    bench
        .fake
        .script()
        .answers
        .push_back(Placed::Unknown("timeout".into()));
    bench.plan.wish(&[BID]);
    bench.open().await;
    for _ in 0..5 {
        bench.after(1_000).await;
    }
    assert_eq!(bench.sent(), 1);
    assert_eq!(bench.engine.desk.gate.ledger().spent, 4.0);

    // The exchange still shows nothing of it: it is given up, and its token is cleared.
    bench.after(UNKNOWN_WAIT_MS).await;
    assert_eq!(bench.fake.script().token_cancels, ["1"]);
    bench.after(100).await;
    assert_eq!(bench.sent(), 2);
}

#[tokio::test]
async fn no_order_leaves_while_the_account_cannot_be_read() {
    let mut bench = Bench::new(true);
    for _ in 0..20 {
        bench.fake.script().accounts.push_back(Err("down".into()));
    }
    bench.plan.wish(&[BID]);
    bench.open().await;
    bench.after(3_100).await;
    assert_eq!(bench.sent(), 0);
}

#[tokio::test]
async fn a_lost_account_connection_cancels_and_waits() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    bench.feed(Input::News(News::Lost)).await;
    assert!(bench.resting().is_empty());
    assert_eq!(bench.sent(), 1);
    // The account is read again before anything new is sent.
    bench.after(100).await;
    bench.after(100).await;
    assert_eq!(bench.sent(), 2);
}

#[tokio::test]
async fn a_lost_or_silent_book_cancels_and_waits() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    bench.feed(Input::Book(ClobMessage::Lost)).await;
    assert!(bench.resting().is_empty());
    bench.after(100).await;
    assert_eq!(bench.sent(), 1);

    bench.feed(book("1", 0.45, 0.47)).await;
    assert_eq!(bench.resting(), [40]);
    bench.after(25_000).await;
    assert!(bench.resting().is_empty());
    bench.after(100).await;
    assert_eq!(bench.sent(), 2);
}

#[tokio::test]
async fn a_new_market_cancels_the_orders_of_the_old_one() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    let mut next = market(bench.now + 300_000);
    (next.up_token, next.down_token) = ("3".into(), "4".into());
    bench.plan.wish(&[]);
    bench.feed(Input::Market(next)).await;
    assert!(bench.resting().is_empty());
}

#[tokio::test]
async fn orders_of_another_program_are_left_alone_by_a_bot_that_only_takes() {
    for (rests, left) in [(false, 1), (true, 0)] {
        let mut bench = Bench::new(rests);
        bench.fake.script().open.push(OpenInfo {
            id: "not-mine".into(),
            token: "1".into(),
            action: Action::Buy,
            cents: 20,
            shares: 5.0,
            matched: 0.0,
        });
        bench.open().await;
        bench.after(3_100).await;
        assert_eq!(bench.fake.script().open.len(), left);
        assert!(bench.engine.stop(&mut bench.replies).await);
        assert_eq!(bench.fake.script().token_cancels.is_empty(), !rests);
    }
}

#[tokio::test]
async fn stopping_cancels_an_order_still_on_its_way() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.feed(Input::Market(market(bench.now))).await;
    bench.feed(Input::Tick).await;
    // Sent, and its answer not read yet.
    bench.engine.handle(book("1", 0.45, 0.47), bench.now);
    assert_eq!(bench.engine.in_flight(), 1);
    assert!(bench.engine.stop(&mut bench.replies).await);
    assert!(bench.resting().is_empty());
    assert_eq!(bench.fake.script().token_cancels, ["1", "2"]);
    // Nothing is sent afterwards.
    bench.after(5_000).await;
    bench.feed(book("1", 0.45, 0.47)).await;
    assert_eq!(bench.sent(), 1);
}

#[tokio::test]
async fn the_loss_of_the_day_halts_the_program() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    let mut fill = crate::exchange::Execution {
        trade: "t".into(),
        order: "order-1".into(),
        token: "1".into(),
        action: Action::Buy,
        price: 0.40,
        shares: 10.0,
        time_ms: bench.now,
        failed: false,
    };
    bench.feed(Input::News(News::Execution(fill.clone()))).await;
    bench.plan.wish(&[]);
    bench.after(100).await;
    assert_eq!(bench.engine.halted(), None);

    // A buyer now offers nothing: all 4 dollars are lost.
    bench.feed(book("1", 0.01, 0.03)).await;
    fill.trade = "t2".into();
    fill.shares = 4.0;
    bench.feed(Input::News(News::Execution(fill))).await;
    bench.after(100).await;
    assert_eq!(bench.engine.halted(), Some(LOSS_REASON));
}

#[tokio::test]
async fn a_restart_keeps_the_day_and_reads_the_wallet() {
    let dir = std::env::temp_dir().join(format!("updown-restart-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let file = dir.join("day.json");
    let _ = std::fs::remove_file(&file);

    let gate = Gate::new(limits(), Ledger::default(), Some(file.clone()), 20_000);
    let mut first = Bench::with(true, gate);
    first.plan.wish(&[BID]);
    first.open().await;
    assert_eq!(first.sent(), 1);
    // The program dies here. The order is still on the exchange, 4 shares of it traded.
    let fake = first.fake.clone();
    fake.script().wallet.insert("1".into(), 4.0);
    let market = market(first.now);
    drop(first);

    let found = crate::start::recover(&fake, &market, true).await.unwrap();
    assert!(fake.script().open.is_empty());
    assert_eq!(found, [("1".to_string(), 4.0), ("2".to_string(), 0.0)]);

    let ledger = Ledger::load(&file).unwrap();
    assert_eq!(ledger.spent, 4.0);
    let mut second = Bench::with(true, Gate::new(limits(), ledger, Some(file), 20_000));
    for (token, shares) in found {
        second.engine.found(token, shares);
    }
    second.open().await;
    let gate = &second.engine.desk.gate;
    assert_eq!(gate.ledger().held("1"), 4.0);
    // Counted at the price a buyer offers, so neither a gain nor a loss.
    assert!(gate.ledger().loss().abs() < 1e-9);
    // What was spent before the restart still counts.
    assert!(gate.ledger().spent >= 4.0);
    std::fs::remove_dir_all(dir).unwrap();
}

#[tokio::test]
async fn a_held_market_that_never_gets_a_result_counts_as_lost() {
    let mut bench = Bench::new(true);
    bench.plan.wish(&[BID]);
    bench.open().await;
    let fill = crate::exchange::Execution {
        trade: "t".into(),
        order: "order-1".into(),
        token: "1".into(),
        action: Action::Buy,
        price: 0.40,
        shares: 10.0,
        time_ms: bench.now,
        failed: false,
    };
    bench.plan.wish(&[]);
    bench.feed(Input::News(News::Execution(fill))).await;
    bench.after(600_000).await;
    assert!(!bench.engine.take_lookups().is_empty());
    bench.after(4_000_000).await;
    assert_eq!(bench.engine.desk.gate.ledger().held("1"), 0.0);
    assert_eq!(bench.engine.desk.counts.lost, 1);
    assert!(bench.engine.desk.gate.ledger().loss() >= 0.0);
}

struct Life {
    fake: Fake,
    state: serde_json::Value,
    outcome: crate::runner::Outcome,
}

/// Runs a whole program with one waiting order, then lets `end` make it stop.
async fn live_and_stop(name: &str, end: fn(&Scripted, &std::path::Path)) -> Life {
    let root = std::env::temp_dir().join(format!("updown-life-{name}-{}", std::process::id()));
    let now = now_ms();
    let fake = Fake::default();
    let plan = Scripted::new(true);
    plan.wish(&[BID]);
    let config = Config {
        paper: false,
        sync_every_ms: Some(50),
    };
    let gate = Gate::new(limits(), Ledger::default(), None, 20_000);
    let (engine, replies) = Engine::new(plan.clone(), Arc::new(fake.clone()), gate, config, now);
    let (inputs, received) = unbounded_channel();
    let (lookups, _wanted) = unbounded_channel();
    let files = Run::create(&root, "maker", now).unwrap();
    let dir = files.dir().to_path_buf();
    let running = Running {
        bot: "maker",
        engine,
        replies,
        inputs: received,
        lookups,
        files,
        tick: Duration::from_millis(20),
    };
    // The program reads the real clock: this market opens now, whatever the time is.
    let mut open = market(now);
    open.start = now / 1000;
    inputs.send(Input::Market(open)).unwrap();
    let watcher = {
        let (fake, plan, dir) = (fake.clone(), plan.clone(), dir.clone());
        tokio::spawn(async move {
            while fake.script().open.is_empty() {
                inputs.send(book("1", 0.45, 0.47)).unwrap();
                tokio::time::sleep(Duration::from_millis(30)).await;
            }
            end(&plan, &dir);
            // Kept open so that the program does not stop for lack of data.
            tokio::time::sleep(Duration::from_secs(30)).await;
            drop(inputs);
        })
    };
    let outcome =
        tokio::time::timeout(Duration::from_secs(20), running.run(std::future::pending()))
            .await
            .expect("the program did not stop");
    watcher.abort();
    let text = std::fs::read_to_string(dir.join("state.json")).unwrap();
    std::fs::remove_dir_all(root).unwrap();
    Life {
        fake,
        state: serde_json::from_str(&text).unwrap(),
        outcome,
    }
}

#[tokio::test]
async fn the_stop_file_cancels_everything() {
    let life = live_and_stop("file", |_, dir| {
        std::fs::write(dir.join("stop"), "").unwrap();
    })
    .await;
    assert_eq!(life.outcome.reason, "stop file");
    assert!(life.outcome.all_cancelled);
    assert!(life.fake.script().open.is_empty());
    assert_eq!(life.state["status"], "stopped");
    assert_eq!(life.state["bot"], "maker");
    assert_eq!(life.state["mode"], "real");
    assert_eq!(life.state["strategies"][0]["orders"], serde_json::json!([]));
    let limits = life.state["limits"].as_array().unwrap();
    assert_eq!(limits.len(), 4);
    assert!(limits
        .iter()
        .all(|l| l["used"].is_number() && l["max"].is_number()));
}

#[tokio::test]
async fn a_panic_cancels_everything() {
    let life = live_and_stop("panic", |plan, _| {
        plan.plan.lock().unwrap().panic = true;
    })
    .await;
    assert_eq!(life.outcome.reason, "an internal error");
    assert_eq!(life.outcome.status, Status::Halted);
    assert!(life.fake.script().open.is_empty());
    assert_eq!(life.state["status"], "halted");
}

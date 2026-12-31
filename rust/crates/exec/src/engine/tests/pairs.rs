//! Splits and merges with real money, with something scripted in place of the chain.

use std::collections::VecDeque;

use tokio::sync::oneshot;

use super::*;
use crate::gate::Refusal;
use crate::pairs::{Answer, Answered, Change, Pairs};

const SPLIT: Wish = Wish::Split { pairs: 20.0 };
const MERGE: Wish = Wish::Merge { at_least: 5.0 };

/// What the next call does. Without a plan, it never answers.
enum Next {
    Say(Answer),
    When(oneshot::Receiver<Answer>),
}

#[derive(Default)]
struct Calls {
    asked: Vec<(Change, String, f64)>,
    next: VecDeque<Next>,
}

#[derive(Clone, Default)]
struct Chain(Arc<Mutex<Calls>>);

impl Chain {
    fn says(&self, answer: Answer) {
        self.0.lock().unwrap().next.push_back(Next::Say(answer));
    }

    /// The test decides when the answer arrives.
    fn holds(&self) -> oneshot::Sender<Answer> {
        let (sender, receiver) = oneshot::channel();
        self.0.lock().unwrap().next.push_back(Next::When(receiver));
        sender
    }

    fn asked(&self) -> Vec<(Change, f64)> {
        let calls = self.0.lock().unwrap();
        calls.asked.iter().map(|c| (c.0, c.2)).collect()
    }
}

impl Pairs for Chain {
    fn run(&self, change: Change, market: &str, pairs: f64) -> Answered {
        let mut calls = self.0.lock().unwrap();
        calls.asked.push((change, market.to_string(), pairs));
        let next = calls.next.pop_front();
        Box::pin(async move {
            match next {
                Some(Next::Say(answer)) => answer,
                Some(Next::When(receiver)) => receiver.await.unwrap(),
                None => std::future::pending().await,
            }
        })
    }
}

fn wide() -> Limits {
    Limits {
        max_order: Some(25.0),
        max_market: Some(50.0),
        max_day: Some(100.0),
        max_loss: Some(30.0),
    }
}

/// A spending file in a folder of its own.
fn file(name: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!("updown-pairs-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir.join("day.json")
}

fn remove(file: std::path::PathBuf) {
    std::fs::remove_dir_all(file.parent().unwrap()).unwrap();
}

async fn bench(gate: Gate) -> (Bench, Chain) {
    let mut bench = Bench::with(true, gate);
    let chain = Chain::default();
    bench.engine.set_pairs(Arc::new(chain.clone()));
    bench.open().await;
    (bench, chain)
}

async fn new_bench() -> (Bench, Chain) {
    bench(Gate::new(wide(), Ledger::default(), None, 20_000)).await
}

fn wallet(bench: &Bench, up: f64, down: f64) {
    let mut script = bench.fake.script();
    script.wallet.insert("1".into(), up);
    script.wallet.insert("2".into(), down);
}

/// Spent today, spent here, paid, received, shares of Up and of Down.
fn book_of(bench: &Bench) -> (f64, f64, f64, f64, f64, f64) {
    let ledger = bench.engine.desk.gate.ledger();
    let here = &ledger.markets[&market(bench.now).slug];
    (
        ledger.spent,
        here.spent,
        ledger.paid,
        ledger.received,
        ledger.held("1"),
        ledger.held("2"),
    )
}

/// Asks once, then stops asking.
async fn ask(bench: &mut Bench, wish: Wish) {
    bench.plan.wish(&[wish]);
    bench.after(100).await;
    bench.plan.wish(&[]);
}

/// Asks once, without waiting for the answer.
fn ask_and_leave(bench: &mut Bench, wish: Wish) {
    bench.plan.wish(&[wish]);
    bench.now += 100;
    bench.engine.handle(Input::Tick, bench.now);
    bench.plan.wish(&[]);
}

async fn split_done(bench: &mut Bench, chain: &Chain) {
    wallet(bench, 20.0, 20.0);
    chain.says(Answer::Done(20.0));
    ask(bench, SPLIT).await;
}

fn texts(bench: &mut Bench) -> String {
    let events = bench.engine.take_events();
    let texts: Vec<String> = events.into_iter().filter_map(|e| e.text).collect();
    texts.join("\n")
}

#[tokio::test(start_paused = true)]
async fn a_split_counts_in_the_limits_before_it_is_asked() {
    let path = file("before");
    let gate = Gate::new(wide(), Ledger::default(), Some(path.clone()), 20_000);
    let (mut bench, chain) = bench(gate).await;
    ask_and_leave(&mut bench, SPLIT);
    ask_and_leave(&mut bench, SPLIT);

    assert_eq!(chain.asked(), [(Change::Split, 20.0)]);
    assert_eq!(book_of(&bench), (20.0, 20.0, 0.0, 0.0, 0.0, 0.0));
    let saved = Ledger::load(&path).unwrap();
    let here = &saved.markets[&market(bench.now).slug];
    assert_eq!((saved.spent, here.spent, here.split), (20.0, 20.0, 20.0));
    remove(path);
}

#[tokio::test(start_paused = true)]
async fn a_split_that_happened_gives_the_shares_the_account_shows() {
    let (mut bench, chain) = new_bench().await;
    split_done(&mut bench, &chain).await;
    assert_eq!(book_of(&bench), (20.0, 20.0, 20.0, 0.0, 20.0, 20.0));
    assert!(bench.engine.desk.gate.ledger().loss().abs() < 1e-9);
    assert!(texts(&mut bench).contains("20.00 dollars split into pairs"));
    // Once in a market.
    ask(&mut bench, SPLIT).await;
    assert_eq!(chain.asked().len(), 1);
}

#[tokio::test(start_paused = true)]
async fn shares_the_account_does_not_show_are_not_counted() {
    let (mut bench, chain) = new_bench().await;
    wallet(&bench, 20.0, 12.0);
    chain.says(Answer::Done(20.0));
    ask(&mut bench, SPLIT).await;
    assert_eq!(book_of(&bench), (20.0, 20.0, 16.0, 0.0, 20.0, 12.0));
}

#[tokio::test(start_paused = true)]
async fn a_refused_split_counts_nothing() {
    let (mut bench, chain) = new_bench().await;
    chain.says(Answer::Refused("Not enough money".into()));
    ask(&mut bench, SPLIT).await;
    assert_eq!(book_of(&bench), (0.0, 0.0, 0.0, 0.0, 0.0, 0.0));
    assert!(texts(&mut bench).contains("the split was refused: Not enough money"));
}

#[tokio::test(start_paused = true)]
async fn a_split_with_no_answer_stays_spent_and_nothing_more_is_tried_there() {
    let (mut bench, chain) = new_bench().await;
    chain.says(Answer::Unknown("no answer".into()));
    ask(&mut bench, SPLIT).await;
    assert_eq!(book_of(&bench), (20.0, 20.0, 0.0, 0.0, 0.0, 0.0));
    assert!(texts(&mut bench).contains("no answer about the split"));

    ask(&mut bench, SPLIT).await;
    // Pairs bought on the book are not merged there either.
    let slug = market(bench.now).slug;
    for (token, side) in [("1", Side::Up), ("2", Side::Down)] {
        let intent = half(&slug, token, side);
        bench.engine.desk.gate.adopt(&intent, 10.0, 0.5);
    }
    wallet(&bench, 10.0, 10.0);
    ask(&mut bench, MERGE).await;
    assert_eq!(chain.asked(), [(Change::Split, 20.0)]);
}

#[tokio::test(start_paused = true)]
async fn a_split_with_no_answer_counts_the_shares_that_did_arrive() {
    let (mut bench, chain) = new_bench().await;
    wallet(&bench, 20.0, 20.0);
    chain.says(Answer::Unknown("no answer".into()));
    ask(&mut bench, SPLIT).await;
    assert_eq!(book_of(&bench), (20.0, 20.0, 20.0, 0.0, 20.0, 20.0));
}

fn half(slug: &str, token: &str, side: Side) -> crate::gate::Intent {
    crate::gate::Intent {
        market: slug.into(),
        ends: 0,
        token: token.into(),
        side,
        action: Action::Buy,
        kind: crate::gate::Kind::Rest,
        cents: 50,
        size: crate::gate::Size::Shares(10.0),
    }
}

#[tokio::test(start_paused = true)]
async fn a_split_over_a_limit_is_not_asked() {
    let limits = Limits {
        max_order: Some(19.0),
        ..wide()
    };
    let (mut bench, chain) = bench(Gate::new(limits, Ledger::default(), None, 20_000)).await;
    ask(&mut bench, SPLIT).await;
    assert!(chain.asked().is_empty());
    assert!(bench.engine.desk.gate.ledger().markets.is_empty());
    let refused = format!("the split was refused: {}", Refusal::OrderLimit);
    assert!(texts(&mut bench).contains(&refused));
}

#[tokio::test(start_paused = true)]
async fn a_restart_does_not_split_the_same_market_again() {
    let path = file("restart");
    let gate = Gate::new(wide(), Ledger::default(), Some(path.clone()), 20_000);
    let (mut first, _) = bench(gate).await;
    ask_and_leave(&mut first, SPLIT);
    drop(first);

    let ledger = Ledger::load(&path).unwrap();
    let (mut second, chain) = bench(Gate::new(wide(), ledger, Some(path.clone()), 20_000)).await;
    ask(&mut second, SPLIT).await;
    assert!(chain.asked().is_empty());
    assert_eq!(second.engine.desk.gate.ledger().spent, 20.0);
    remove(path);
}

#[tokio::test(start_paused = true)]
async fn a_merge_gives_the_money_back_once_it_is_done() {
    let (mut bench, chain) = new_bench().await;
    split_done(&mut bench, &chain).await;
    let answer = chain.holds();
    ask_and_leave(&mut bench, MERGE);
    ask_and_leave(&mut bench, MERGE);
    assert_eq!(chain.asked()[1..], [(Change::Merge, 20.0)]);
    // Nothing comes back before the answer, and the shares cannot be sold meanwhile.
    assert_eq!(book_of(&bench), (20.0, 20.0, 20.0, 0.0, 20.0, 20.0));
    assert_eq!(bench.engine.desk.gate.free_shares("1"), 0.0);

    answer.send(Answer::Done(20.0)).unwrap();
    bench.settle().await;
    assert_eq!(book_of(&bench), (20.0, 20.0, 20.0, 20.0, 0.0, 0.0));
    assert!(texts(&mut bench).contains("20.00 pairs merged back into dollars"));
}

#[tokio::test(start_paused = true)]
async fn a_refused_merge_frees_the_shares_and_waits_before_the_next() {
    let (mut bench, chain) = new_bench().await;
    split_done(&mut bench, &chain).await;
    chain.says(Answer::Refused("busy".into()));
    ask(&mut bench, MERGE).await;
    assert_eq!(bench.engine.desk.gate.free_shares("1"), 20.0);
    ask(&mut bench, MERGE).await;
    assert_eq!(chain.asked().len(), 2);

    bench.now += 30_000;
    bench.feed(book("1", 0.45, 0.47)).await;
    bench.feed(book("2", 0.53, 0.55)).await;
    chain.says(Answer::Done(20.0));
    ask(&mut bench, MERGE).await;
    assert_eq!(chain.asked().len(), 3);
    assert_eq!(bench.engine.desk.gate.ledger().held("1"), 0.0);
}

#[tokio::test(start_paused = true)]
async fn a_merge_with_no_answer_is_not_tried_again() {
    let (mut bench, chain) = new_bench().await;
    split_done(&mut bench, &chain).await;
    chain.says(Answer::Unknown("no answer".into()));
    ask(&mut bench, MERGE).await;
    bench.now += 60_000;
    ask(&mut bench, MERGE).await;
    assert_eq!(chain.asked().len(), 2);
    // The account still shows the shares.
    assert_eq!(book_of(&bench), (20.0, 20.0, 20.0, 0.0, 20.0, 20.0));
}

#[tokio::test(start_paused = true)]
async fn a_merge_with_no_answer_is_recorded_when_the_shares_are_gone() {
    let (mut bench, chain) = new_bench().await;
    split_done(&mut bench, &chain).await;
    wallet(&bench, 0.0, 0.0);
    chain.says(Answer::Unknown("no answer".into()));
    ask(&mut bench, MERGE).await;
    assert_eq!(book_of(&bench), (20.0, 20.0, 20.0, 20.0, 0.0, 0.0));
}

#[tokio::test(start_paused = true)]
async fn a_split_waits_its_turn() {
    let (mut bench, chain) = new_bench().await;
    split_done(&mut bench, &chain).await;
    let answer = chain.holds();
    ask_and_leave(&mut bench, MERGE);

    bench.now += 300_000;
    bench
        .engine
        .handle(Input::Market(market(bench.now)), bench.now);
    ask_and_leave(&mut bench, SPLIT);
    assert_eq!(chain.asked().len(), 2);

    wallet(&bench, 0.0, 0.0);
    answer.send(Answer::Done(20.0)).unwrap();
    bench.plan.wish(&[]);
    for _ in 0..10 {
        if chain.asked().len() == 3 {
            break;
        }
        let reply = bench.replies.recv().await.unwrap();
        bench.engine.reply(reply, bench.now);
    }
    assert_eq!(chain.asked()[2], (Change::Split, 20.0));
}

#[tokio::test(start_paused = true)]
async fn stopping_with_a_split_on_its_way_keeps_it_counted() {
    let (mut bench, chain) = new_bench().await;
    ask_and_leave(&mut bench, SPLIT);
    bench.engine.stop(&mut bench.replies).await;
    assert_eq!(chain.asked().len(), 1);
    assert_eq!(book_of(&bench).0, 20.0);
    assert!(texts(&mut bench).contains("was still running"));
}

#[tokio::test(start_paused = true)]
async fn a_simulation_asks_nothing() {
    let now = opening();
    let config = Config {
        paper: true,
        sync_every_ms: None,
    };
    let gate = Gate::new(wide(), Ledger::default(), None, 20_000);
    let plan = Scripted::new(true);
    let (mut engine, _replies) =
        Engine::new(plan.clone(), Arc::new(Fake::default()), gate, config, now);
    let chain = Chain::default();
    engine.set_pairs(Arc::new(chain.clone()));
    engine.handle(Input::Market(market(now)), now);
    plan.wish(&[SPLIT]);
    engine.handle(Input::Tick, now);
    assert!(chain.asked().is_empty());
    assert_eq!(engine.desk.gate.ledger().held("1"), 20.0);
}

/// The wallet is read when the program starts and recorded at the first book, which may
/// come after a split.
#[tokio::test(start_paused = true)]
async fn what_was_read_at_the_start_does_not_undo_a_later_split_or_merge() {
    for merged in [false, true] {
        let gate = Gate::new(wide(), Ledger::default(), None, 20_000);
        let mut bench = Bench::with(true, gate);
        let chain = Chain::default();
        bench.engine.set_pairs(Arc::new(chain.clone()));
        bench.engine.found("1".into(), 3.0);
        bench.engine.found("2".into(), 0.0);
        bench.feed(Input::Market(market(bench.now))).await;
        wallet(&bench, 23.0, 20.0);
        chain.says(Answer::Done(20.0));
        chain.says(Answer::Done(20.0));
        // The first look at the view comes with a tick, no book yet.
        ask_and_leave(&mut bench, SPLIT);
        bench.settle().await;
        if merged {
            ask_and_leave(&mut bench, MERGE);
            bench.settle().await;
        }
        bench.feed(book("1", 0.45, 0.47)).await;
        bench.feed(book("2", 0.53, 0.55)).await;

        let ledger = bench.engine.desk.gate.ledger();
        let left = if merged { 0.0 } else { 20.0 };
        assert_eq!((ledger.held("1"), ledger.held("2")), (left + 3.0, left));
    }
}

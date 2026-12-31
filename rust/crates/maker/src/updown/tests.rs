//! The `updown` command is replaced by `examples/fake_updown.rs`: no network, no real
//! key.

use std::fs;

use tokio::sync::mpsc::UnboundedReceiver;
use updown_core::clob::ClobMessage;
use updown_core::clock::now_ms;
use updown_core::market::Market;
use updown_core::runfiles::Status;
use updown_exec::engine::{Config, Engine, Reply};
use updown_exec::fake::Fake;
use updown_exec::gate::Gate;
use updown_exec::ledger::Ledger;
use updown_exec::strategy::Input;

use super::*;
use crate::presets::find;
use crate::strategy::Maker;

const PRIVATE: &str = "0x1111111111111111111111111111111111111111111111111111111111111111";
const WALLET: &str = "0x2222222222222222222222222222222222222222";
const RELAYER: &str = "test-relayer-key";
const RELAYER_FROM: &str = "0x3333333333333333333333333333333333333333";

fn token() -> String {
    "7a".repeat(32)
}

/// Cargo builds the examples in a folder above this test, how far depends on its version.
fn program() -> PathBuf {
    let test = std::env::current_exe().unwrap();
    let name = format!("examples/fake_updown{}", std::env::consts::EXE_SUFFIX);
    let mut found = test.ancestors().map(|folder| folder.join(&name));
    found
        .find(|path| path.exists())
        .expect("cargo test builds it")
}

/// The data folder of one test, with what the fake command must do.
struct Folder(PathBuf);

impl Folder {
    fn new(name: &str, mode: &str) -> Folder {
        let id = std::process::id();
        let folder = std::env::temp_dir().join(format!("updown-maker-{name}-{id}"));
        let _ = fs::remove_dir_all(&folder);
        fs::create_dir_all(&folder).unwrap();
        fs::write(folder.join("mode"), mode).unwrap();
        Folder(folder)
    }

    fn read(&self, file: &str) -> String {
        fs::read_to_string(self.0.join(file)).unwrap_or_default()
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn keys(signature: &str) -> Keys {
    Keys::read(|name| {
        match name {
            keys::PRIVATE_KEY => Some(PRIVATE),
            keys::FUNDER => Some(WALLET),
            keys::SIGNATURE_TYPE => Some(signature),
            _ => None,
        }
        .map(String::from)
    })
    .unwrap()
}

fn relayer(name: &str) -> Option<String> {
    match name {
        RELAYER_KEY => Some(RELAYER.into()),
        RELAYER_ADDRESS => Some(RELAYER_FROM.into()),
        _ => None,
    }
}

fn limits() -> Limits {
    Limits {
        max_order: Some(25.0),
        max_market: Some(60.0),
        max_day: Some(100.0),
        max_loss: Some(30.0),
    }
}

fn updown(folder: &Folder) -> Box<Updown> {
    Box::new(Updown::new(program(), folder.0.clone(), relayer))
}

fn allowed(folder: &Folder) -> Arc<dyn Pairs> {
    let updown = updown(folder);
    updown.check(&keys("deposit")).unwrap();
    updown.allow(&keys("deposit"), limits()).unwrap()
}

async fn answer(mode: &str, change: Change) -> Answer {
    let folder = Folder::new(&format!("{mode}-{change:?}"), mode);
    allowed(&folder)
        .run(change, "btc-updown-5m-300", 20.0)
        .await
}

fn hides_the_secrets(text: &str) {
    for secret in [PRIVATE, WALLET, RELAYER, RELAYER_FROM, &token()] {
        assert!(!text.contains(secret), "{text}");
    }
}

#[tokio::test]
async fn the_permit_is_for_the_day_and_the_keys_go_to_the_command_only() {
    let folder = Folder::new("done", "ok");
    let runner = allowed(&folder);
    let split = runner.run(Change::Split, "btc-updown-5m-300", 20.0).await;
    assert_eq!(split, Answer::Done(20.0));
    let merge = runner.run(Change::Merge, "btc-updown-5m-300", 7.5).await;
    assert_eq!(merge, Answer::Done(7.5));

    let data = folder.0.display();
    let calls = folder.read("calls");
    let calls: Vec<&str> = calls.lines().collect();
    assert_eq!(
        calls,
        [
            format!("permit --help --data {data}"),
            format!("permit --max 100 --data {data}"),
            format!("split btc-updown-5m-300 20.00 --real --json --data {data}"),
            format!("merge btc-updown-5m-300 7.50 --real --json --data {data}"),
        ]
    );
    let given = format!(
        "{} {PRIVATE} {WALLET} deposit {RELAYER} {RELAYER_FROM}",
        token()
    );
    assert_eq!(folder.read("env").lines().next(), Some(given.as_str()));
    // Neither on the command line nor in this program's own environment.
    hides_the_secrets(&folder.read("calls"));
    assert!(std::env::var(PERMIT).is_err());
}

#[tokio::test]
async fn a_refusal_is_told_apart_from_no_answer() {
    let refused = answer("refused", Change::Split).await;
    assert_eq!(refused, Answer::Refused("Not enough money".into()));
    for (mode, why) in [
        ("unknown", "No answer in time"),
        ("paper", "nothing real"),
        ("broken", "cannot be read"),
        ("other", "cannot be read"),
    ] {
        let Answer::Unknown(text) = answer(mode, Change::Merge).await else {
            panic!("{mode} must leave a doubt");
        };
        assert!(text.contains(why), "{mode}: {text}");
    }
}

#[tokio::test]
async fn silence_is_not_waited_for_after_the_limit() {
    assert_eq!(LIMIT, Duration::from_secs(120));
    let folder = Folder::new("silent", "silent");
    let allowed = Allowed {
        limit: Duration::from_millis(300),
        ..bare(program(), folder.0.clone())
    };
    let split = allowed.run(Change::Split, "btc-updown-5m-300", 20.0).await;
    assert!(matches!(split, Answer::Unknown(text) if text.contains("in time")));
}

#[tokio::test]
async fn what_the_command_says_is_shown_without_keys() {
    let Answer::Refused(text) = answer("leaky", Change::Split).await else {
        panic!("refused");
    };
    assert!(text.starts_with("bad call with"));
    hides_the_secrets(&text);
}

#[test]
fn it_refuses_to_start_without_what_splitting_needs() {
    let folder = Folder::new("check", "ok");
    let fails = |updown: Updown, signature: &str, words: &str| {
        let text = format!("{:#}", updown.check(&keys(signature)).unwrap_err());
        assert!(text.contains(words), "{text}");
        hides_the_secrets(&text);
    };
    fails(*updown(&folder), "proxy", "UPDOWN_SIGNATURE");
    let without = Updown::new(program(), folder.0.clone(), |_| None);
    fails(without, "deposit", "UPDOWN_RELAYER_KEY");
    assert_eq!(folder.read("calls"), "");

    let missing = folder.0.join("no-such-program");
    let missing = Updown::new(missing, folder.0.clone(), relayer);
    fails(missing, "deposit", "--updown");
    fs::write(folder.0.join("mode"), "old").unwrap();
    fails(*updown(&folder), "deposit", "too old");
}

#[test]
fn without_a_permit_nothing_starts() {
    let folder = Folder::new("denied", "denied");
    let Err(problem) = updown(&folder).allow(&keys("deposit"), limits()) else {
        panic!("no permit was given");
    };
    assert!(format!("{problem:#}").contains("no permit"));
}

/// The command with a permit and nothing in its environment.
fn bare(program: PathBuf, data: PathBuf) -> Allowed {
    Allowed {
        program,
        data,
        secrets: Vec::new(),
        limit: LIMIT,
    }
}

#[tokio::test]
async fn a_command_that_disappeared_sent_nothing() {
    let allowed = bare("no-such-updown-command".into(), "data".into());
    let split = allowed.run(Change::Split, "btc-updown-5m-300", 20.0).await;
    assert!(matches!(split, Answer::Refused(_)));
}

/// It opens now, so that the test never falls in its last seconds.
fn market() -> Market {
    let start = now_ms() / 1000;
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

fn book(token: &str) -> Input<()> {
    Input::Book(ClobMessage::Snapshot {
        token: token.into(),
        bids: vec![(0.49, 100.0)],
        asks: vec![(0.51, 100.0)],
    })
}

async fn settle(engine: &mut Engine<Maker, Fake>, replies: &mut UnboundedReceiver<Reply>) {
    while engine.in_flight() > 0 {
        let reply = replies.recv().await.unwrap();
        engine.reply(reply, now_ms());
    }
}

#[tokio::test]
async fn the_mix_strategy_splits_and_merges_and_writes_no_secret() {
    let folder = Folder::new("mix", "ok");
    let spending = folder.0.join("day.json");
    let gate = Gate::new(limits(), Ledger::default(), Some(spending), 20_000);
    let fake = Fake::default();
    fake.script().wallet.insert("1".into(), 20.0);
    fake.script().wallet.insert("2".into(), 20.0);
    let maker = Maker::new(find("mix").unwrap(), 5.0, true);
    let config = Config {
        paper: false,
        sync_every_ms: Some(3_000),
    };
    let (mut engine, mut replies) =
        Engine::new(maker, Arc::new(fake.clone()), gate, config, now_ms());
    engine.set_pairs(allowed(&folder));

    engine.handle(Input::Market(market()), now_ms());
    settle(&mut engine, &mut replies).await;
    assert_eq!(engine.desk.gate.ledger().held("1"), 20.0);
    fake.script().wallet.clear();
    for input in [Input::Tick, book("1"), book("2")] {
        engine.handle(input, now_ms());
        settle(&mut engine, &mut replies).await;
    }
    let ledger = engine.desk.gate.ledger();
    assert_eq!((ledger.held("1"), ledger.received), (0.0, 20.0));
    let calls = folder.read("calls");
    assert!(
        calls.contains("split") && calls.contains("merge"),
        "{calls}"
    );

    let events = serde_json::to_string(&engine.take_events()).unwrap();
    assert!(events.contains("split into pairs") && events.contains("merged back"));
    let state = engine.state("maker", Status::Running, None, now_ms());
    hides_the_secrets(&events);
    hides_the_secrets(&serde_json::to_string(&state).unwrap());
    hides_the_secrets(&folder.read("day.json"));
}

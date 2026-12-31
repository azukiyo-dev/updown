use std::fs;
use std::path::PathBuf;

use clap::Parser;
use serde_json::json;
use updown_core::tape::{header, line};

use super::*;
use crate::cli::{Args, Command};

const START: i64 = 1_800_000_000;
const SLUG: &str = "btc-updown-5m-1800000000";

fn at(ms: i64) -> i64 {
    START * 1000 + ms
}

fn book(token: &str, bid: f64, ask: f64) -> Record {
    Record::Book(ClobMessage::Snapshot {
        token: token.into(),
        bids: vec![(bid, 10.0)],
        asks: vec![(ask, 10.0)],
    })
}

/// Someone sells through the price.
fn sold(token: &str, price: f64, ms: i64) -> (i64, Record) {
    let trade = Record::Book(ClobMessage::Trade {
        token: token.into(),
        price,
        shares: 40.0,
        taker: Action::Sell,
        time_ms: at(ms),
    });
    (at(ms), trade)
}

fn tape() -> String {
    let market = Record::Market(Market {
        slug: SLUG.into(),
        asset: "btc".into(),
        minutes: 5,
        start: START,
        up_token: "up".into(),
        down_token: "down".into(),
        condition_id: String::new(),
    });
    let records = [
        (at(0), market),
        (at(500), book("up", 0.40, 0.45)),
        (at(500), book("down", 0.55, 0.60)),
        sold("up", 0.39, 2000),
        sold("down", 0.54, 4000),
        sold("up", 0.39, 6000),
        (at(7000), Record::Tick),
    ];
    let lines = records.iter().map(|(time, record)| line(*time, record));
    std::iter::once(header(true))
        .chain(lines)
        .collect::<Vec<_>>()
        .join("\n")
}

/// Two orders that the model and the exchange judge differently, and one they agree on.
fn journal() -> String {
    let event = |ms: i64, kind: &str, side: &str, price: f64| {
        json!({"time": at(ms), "strategy": "spread-3", "market": SLUG, "kind": kind,
               "side": side, "action": "buy", "price": price, "shares": 5.0})
        .to_string()
    };
    [
        event(1000, "order", "up", 0.40),
        event(2100, "fill", "up", 0.40),
        // Cancelled before the sale, yet filled for real.
        event(3000, "order", "down", 0.55),
        event(3500, "cancel", "down", 0.55),
        event(4100, "fill", "down", 0.55),
        // Left waiting: only the model fills it.
        event(5000, "order", "up", 0.40),
    ]
    .join("\n")
}

fn files(name: &str) -> (PathBuf, PathBuf, PathBuf) {
    let folder = std::env::temp_dir().join(format!("updown-journal-{name}-{}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    let (tape_file, journal_file) = (folder.join("tape.jsonl"), folder.join("events.jsonl"));
    fs::write(&tape_file, tape()).unwrap();
    fs::write(&journal_file, journal()).unwrap();
    (folder, tape_file, journal_file)
}

fn replay_args(tape: &Path, journal: &Path, more: &[&str]) -> ReplayArgs {
    let mut line = vec!["updown-maker-sim", "replay", tape.to_str().unwrap()];
    line.extend(["--journal", journal.to_str().unwrap()]);
    line.extend(more);
    match Args::try_parse_from(line).unwrap().command {
        Some(Command::Replay(args)) => args,
        _ => panic!("not a replay"),
    }
}

fn compared(args: &ReplayArgs) -> String {
    let source = Source::open(args).unwrap();
    compare(args, source, args.journal.as_deref().unwrap()).unwrap()
}

#[test]
fn the_orders_of_a_journal_are_filled_by_the_model_and_compared() {
    let (folder, tape, journal) = files("compare");
    let report = compared(&replay_args(&tape, &journal, &[]));
    assert!(
        report.starts_with("3 orders of the journal placed"),
        "{report}"
    );
    let found = "Real shares that the replay also filled: 5.00 of 10.00 (50%)";
    assert!(report.contains(found), "{report}");
    let real = "Replayed shares that were filled for real: 5.00 of 10.00 (50%)";
    assert!(report.contains(real), "{report}");
    let missed = "btc-updown-5m-1800000000 at 4.1 s: buy Down 5.00 at 55 c";
    assert!(report.contains(missed), "{report}");
    fs::remove_dir_all(folder).unwrap();
}

#[test]
fn late_cancellations_change_what_the_model_fills() {
    let (folder, tape, journal) = files("late");
    let args = replay_args(&tape, &journal, &["--cancel-shift-ms", "1000"]);
    let report = compared(&args);
    let found = "Real shares that the replay also filled: 10.00 of 10.00 (100%)";
    assert!(report.contains(found), "{report}");
    fs::remove_dir_all(folder).unwrap();
}

#[test]
fn nothing_counts_after_the_exchange_refuses_for_lack_of_money() {
    let (folder, tape, journal) = files("money");
    let refusal = json!({"time": at(3200), "market": SLUG, "kind": "refused", "side": "up",
                         "action": "buy", "price": 0.40, "shares": 5.0,
                         "text": "not enough balance / allowance"});
    let text = fs::read_to_string(&journal).unwrap();
    fs::write(&journal, format!("{text}\n{refusal}")).unwrap();
    let report = compared(&replay_args(&tape, &journal, &[]));
    assert!(
        report.contains("Markets cut at a refusal for lack of money: 1"),
        "{report}"
    );
    // The fill at 2 s is kept, the one at 4 s and what follows are not.
    let found = "Real shares that the replay also filled: 5.00 of 5.00 (100%)";
    assert!(report.contains(found), "{report}");
    let real = "Replayed shares that were filled for real: 5.00 of 5.00 (100%)";
    assert!(report.contains(real), "{report}");
    fs::remove_dir_all(folder).unwrap();
}

//! A tape written while a simulated market runs gives the same fills when it is replayed.

use std::fs;
use std::path::{Path, PathBuf};

use clap::Parser;
use serde_json::Value;
use updown_core::runfiles::EventKind;
use updown_core::tape::Writer;
use updown_maker_sim::cli::{Args, Command};
use updown_maker_sim::replay;
use updown_maker_sim::session::Session;
use updown_maker_sim::sim::{Engine, Input, Settings};
use updown_maker_sim::strategy;

mod common;

/// Every strategy there is.
const CHOICE: &str = "all";

fn folder(name: &str) -> PathBuf {
    let folder = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = fs::remove_dir_all(&folder);
    fs::create_dir_all(&folder).unwrap();
    folder
}

/// The fills and settlements, as the lines of an events file.
fn money(lines: impl Iterator<Item = String>) -> Vec<Value> {
    lines
        .map(|line| serde_json::from_str::<Value>(&line).unwrap())
        .filter(|event| event["kind"] == "fill" || event["kind"] == "settled")
        .collect()
}

/// Plays the made-up market as a live run does. Returns what it did with money.
fn live(tape: Option<&Path>) -> Vec<Value> {
    let settings = Settings {
        asset: "btc".into(),
        minutes: 5,
        cash: 300.0,
        log_orders: false,
    };
    let strategies = strategy::select(&[CHOICE.to_string()]).unwrap();
    let mut live = Session::new(Engine::new(settings, strategies), tape).unwrap();
    let mut last = 0;
    for (at, input) in common::market(2) {
        live.handle(at, input);
        last = at;
    }
    live.stop(last + 1000, "Ctrl+C");
    let events = live.engine.take_events();
    let fills = events.iter().filter(|e| e.kind == EventKind::Fill).count();
    assert!(fills > 1000, "{fills}");
    money(events.iter().map(|e| serde_json::to_string(e).unwrap()))
}

/// Replays a tape from the command line. Returns the report and what was done with money.
fn replayed(folder: &Path, tape: &Path) -> (String, Vec<Value>) {
    let runs = folder.join("replays");
    let line = [
        "updown-maker-sim",
        "replay",
        tape.to_str().unwrap(),
        "--strategies",
        CHOICE,
        "--runs-dir",
        runs.to_str().unwrap(),
    ];
    let Some(Command::Replay(args)) = Args::try_parse_from(line).unwrap().command else {
        panic!("not a replay");
    };
    let report = replay::run(&args).unwrap();
    let run = fs::read_dir(runs.join("maker-sim")).unwrap().next();
    let events = run.unwrap().unwrap().path().join("events.jsonl");
    let written = fs::read_to_string(events).unwrap();
    (report, money(written.lines().map(String::from)))
}

fn same(replayed: &[Value], lived: &[Value]) {
    assert_eq!(replayed.len(), lived.len());
    for (replayed, lived) in replayed.iter().zip(lived) {
        assert_eq!(replayed, lived);
    }
}

#[test]
fn a_replayed_tape_gives_the_fills_of_the_live_run() {
    let folder = folder("tape");
    let tape = folder.join("tape.jsonl");
    let lived = live(Some(&tape));
    let (report, money) = replayed(&folder, &tape);
    assert!(report.contains("Pair sellers (pair-seller)"), "{report}");
    same(&money, &lived);

    // Nothing but the public data goes into a tape.
    let text = fs::read_to_string(&tape).unwrap().to_lowercase();
    for word in ["owner", "key", "address", "secret"] {
        assert!(!text.contains(word), "{word}");
    }
}

/// The maker writes neither the ticks nor the results of the markets: the replay adds the
/// ticks and settles from the official average.
#[test]
fn a_tape_without_ticks_or_results_gives_the_same_fills() {
    let folder = folder("tape-of-a-bot");
    let tape = folder.join("tape.jsonl");
    let mut writer = Writer::create(&tape, false).unwrap();
    for (at, input) in common::market(2) {
        if !matches!(input, Input::Tick | Input::Winner { .. }) {
            writer.write(at, &input.record()).unwrap();
        }
    }
    writer.flush().unwrap();
    same(&replayed(&folder, &tape).1, &live(None));
}

use std::collections::BTreeMap;
use std::path::PathBuf;

use serde_json::Value;

use super::*;
use crate::{Action, Side};

fn folder(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("updown-core-{name}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    dir
}

fn state() -> BotState {
    BotState {
        schema: BotState::SCHEMA,
        bot: "maker-sim".into(),
        mode: Mode::Paper,
        status: Status::Running,
        reason: None,
        pid: 7,
        started: 1000,
        time: 2000,
        market: None,
        feeds: BTreeMap::from([("book".into(), 40)]),
        limits: Vec::new(),
        strategies: Vec::new(),
    }
}

#[test]
fn a_run_folder_is_named_after_its_start_and_never_reused() {
    let runs = folder("names");
    let first = Run::create(&runs, "maker-sim", 1_800_000_000_000).unwrap();
    let second = Run::create(&runs, "maker-sim", 1_800_000_000_000).unwrap();
    let name = |run: &Run| run.dir().file_name().unwrap().to_str().unwrap().to_string();
    let stamp = chrono::DateTime::from_timestamp_millis(1_800_000_000_000)
        .unwrap()
        .with_timezone(&chrono::Local)
        .format("%Y%m%d-%H%M%S")
        .to_string();
    assert_eq!(name(&first), stamp);
    assert_eq!(name(&second), format!("{stamp}-2"));
    assert!(first.dir().parent().unwrap().ends_with("maker-sim"));
    fs::remove_dir_all(runs).unwrap();
}

#[test]
fn the_state_is_replaced_with_the_documented_fields() {
    let runs = folder("state");
    let run = Run::create(&runs, "maker", 0).unwrap();
    run.write_state(&state()).unwrap();
    let mut second = state();
    second.status = Status::Stopped;
    second.reason = Some("stop file".into());
    run.write_state(&second).unwrap();
    let text = fs::read_to_string(run.dir().join("state.json")).unwrap();
    let written: Value = serde_json::from_str(&text).unwrap();
    assert_eq!(written["schema"], 1);
    assert_eq!(written["mode"], "paper");
    assert_eq!(written["status"], "stopped");
    assert_eq!(written["reason"], "stop file");
    assert_eq!(written["market"], Value::Null);
    assert_eq!(written["feeds"]["book"], 40);
    assert!(!run.dir().join("state.json.tmp").exists());
    fs::remove_dir_all(runs).unwrap();
}

#[test]
fn events_are_only_added() {
    let runs = folder("events");
    let mut run = Run::create(&runs, "taker", 0).unwrap();
    let mut fill = Event::new(5, EventKind::Fill);
    fill.side = Some(Side::Down);
    fill.action = Some(Action::Buy);
    fill.price = Some(0.4);
    run.append(&[fill]).unwrap();
    run.append(&[Event::new(6, EventKind::Note).text("hello")])
        .unwrap();
    let text = fs::read_to_string(run.dir().join("events.jsonl")).unwrap();
    let lines: Vec<Value> = text
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(lines.len(), 2);
    assert_eq!(lines[0]["kind"], "fill");
    assert_eq!(lines[0]["side"], "down");
    assert_eq!(lines[0]["action"], "buy");
    assert!(lines[0].get("profit").is_none());
    assert_eq!(lines[1]["text"], "hello");
    fs::remove_dir_all(runs).unwrap();
}

#[test]
fn the_stop_file_is_seen() {
    let runs = folder("stop");
    let run = Run::create(&runs, "maker", 0).unwrap();
    assert!(!run.stop_requested());
    fs::write(run.dir().join("stop"), "").unwrap();
    assert!(run.stop_requested());
    fs::remove_dir_all(runs).unwrap();
}

#[test]
fn rounding_removes_float_noise() {
    assert_eq!(round(299.999_999_999_999_94), 300.0);
    assert_eq!(round(-1e-12).to_string(), "0");
}

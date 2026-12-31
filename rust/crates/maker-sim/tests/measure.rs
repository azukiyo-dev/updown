//! Cost of running every strategy at once. Run it by hand:
//! `cargo test --release -p updown-maker-sim --test measure -- --ignored --nocapture`

use std::fs;
use std::path::Path;
use std::time::{Duration, Instant};

use updown_core::clob::ClobMessage;
use updown_core::runfiles::{Run, Status};
use updown_core::Action;
use updown_maker_sim::sim::{curve_points, Engine, Input, Settings};
use updown_maker_sim::strategy;

mod common;

/// Price levels of each side of a book.
const LEVELS: i64 = 40;

/// The made-up market, with many small changes between its snapshots.
fn busy() -> Vec<(i64, Input)> {
    let mut inputs = common::market(LEVELS);
    let changes: Vec<(i64, Input)> = inputs
        .iter()
        .filter_map(|(at, input)| {
            let Input::Book(ClobMessage::Snapshot { token, bids, .. }) = input else {
                return None;
            };
            let change = |i: i64| {
                let level = bids.get(i as usize % bids.len())?;
                let message = ClobMessage::Change {
                    token: token.clone(),
                    side: Action::Buy,
                    price: level.0,
                    shares: 20.0 + i as f64,
                };
                Some((at + 1 + i * 45, Input::Book(message)))
            };
            Some((0..8).filter_map(change).collect::<Vec<_>>())
        })
        .flatten()
        .collect();
    inputs.extend(changes);
    inputs.sort_by_key(|(at, _)| *at);
    inputs
}

fn kind(input: &Input) -> &'static str {
    match input {
        Input::Book(ClobMessage::Snapshot { .. }) => "book snapshot",
        Input::Book(ClobMessage::Change { .. }) => "book change",
        Input::Book(ClobMessage::Trade { .. }) => "trade",
        Input::Tick => "tick",
        _ => "other",
    }
}

#[test]
#[ignore = "a measure, to run in release"]
fn the_time_of_one_turn_and_the_size_of_the_state() {
    let settings = Settings {
        asset: "btc".into(),
        minutes: 5,
        cash: 300.0,
        log_orders: false,
    };
    let strategies = strategy::select(&["all".to_string()]).unwrap();
    let count = strategies.len();
    let mut engine = Engine::new(settings, strategies);
    let mut spent: Vec<(&str, Vec<Duration>)> = Vec::new();
    let mut last = 0;
    for (at, input) in busy() {
        let kind = kind(&input);
        let clock = Instant::now();
        engine.handle(at, input);
        let time = clock.elapsed();
        match spent.iter_mut().find(|(k, _)| *k == kind) {
            Some((_, times)) => times.push(time),
            None => spent.push((kind, vec![time])),
        }
        last = at;
    }
    println!("{count} strategies, {LEVELS} levels a side");
    for (kind, mut times) in spent {
        times.sort();
        let average = times.iter().sum::<Duration>() / times.len() as u32;
        println!(
            "{kind:<14} {:>6} turns, average {average:?}, 99% under {:?}, longest {:?}",
            times.len(),
            times[times.len() * 99 / 100],
            times[times.len() - 1]
        );
    }

    // The state as it is after many markets, when every curve is full.
    let runs = Path::new(env!("CARGO_TARGET_TMPDIR")).join("measure");
    let _ = fs::remove_dir_all(&runs);
    let run = Run::create(&runs, "maker-sim", last).unwrap();
    let mut state = engine.state(last, Status::Running, None);
    let points = curve_points(count) as i64;
    for strategy in &mut state.strategies {
        strategy.curve = (0..points).map(|i| (last + i * 300_000, -12.35)).collect();
    }
    let clock = Instant::now();
    run.write_state(&state).unwrap();
    let write = clock.elapsed();
    let file = run.dir().join("state.json");
    let size = fs::metadata(&file).unwrap().len();
    println!(
        "state.json: {:.2} MB, written in {write:?}",
        size as f64 / 1e6
    );
    println!("state.json: {}", file.display());
}

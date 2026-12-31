//! `updown-maker-sim replay`: a tape played again, as fast as it can be read.

mod journal;
mod source;

use std::time::Instant;

use anyhow::{Context, Result};
use updown_core::runfiles::Status;

use crate::cli::ReplayArgs;
use crate::recorder::Recorder;
use crate::sim::{Engine, Input, Settings, Ticks};
use crate::{stats, strategy};
use source::Source;

/// The files are written this often, in the time of the tape.
const WRITE_EVERY_MS: i64 = 60_000;
const END: &str = "end of the tape";

/// Plays the tape and returns what to print.
pub fn run(args: &ReplayArgs) -> Result<String> {
    let source = Source::open(args)?;
    match &args.journal {
        Some(journal) => journal::compare(args, source, journal),
        None => rank(args, source),
    }
}

/// Runs the strategies on the tape and ranks them.
fn rank(args: &ReplayArgs, source: Source) -> Result<String> {
    let strategies = strategy::select(&args.strategies).map_err(anyhow::Error::msg)?;
    let settings = Settings {
        // The engine takes the asset and the length from the markets of the tape.
        asset: String::new(),
        minutes: 0,
        cash: args.cash,
        log_orders: args.log_orders,
    };
    let mut engine = Engine::new(settings, strategies).with_model(args.model());
    if args.no_refusal {
        engine = engine.without_refusal();
    }

    let clock = Instant::now();
    let recorded_ticks = source.ticks;
    let mut source = source.peekable();
    let first = source.peek().context("the tape holds nothing")?.0;
    let mut recorder = Recorder::create(&args.runs_dir, first)?;
    let (mut ticks, mut written, mut last, mut lines) = (Ticks::default(), first, first, 0u64);
    for (at, record) in source {
        (last, lines) = (at, lines + 1);
        let Some(input) = Input::from_record(record) else {
            continue;
        };
        if !recorded_ticks {
            ticks.before(&mut engine, at);
        }
        engine.handle(at, input);
        if at - written >= WRITE_EVERY_MS {
            recorder.record(&mut engine, Status::Running, None);
            written = at;
        }
    }
    engine.stop(last, END);
    recorder.record(&mut engine, Status::Stopped, Some(END));

    let played = format!(
        "Played {lines} lines, {} s of market data, in {:.1} s.\n",
        (last - first) / 1000,
        clock.elapsed().as_secs_f64()
    );
    Ok(played + &stats::report(recorder.dir(), last)?)
}

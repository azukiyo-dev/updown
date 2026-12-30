//! Writes what the engine did into the folder of the run.

use std::io;
use std::path::Path;

use updown_core::runfiles::{Run, Status};

use crate::sim::Engine;

pub struct Recorder {
    run: Run,
    started_ms: i64,
}

impl Recorder {
    pub fn create(runs_dir: &Path, started_ms: i64) -> io::Result<Recorder> {
        let run = Run::create(runs_dir, "maker-sim", started_ms)?;
        Ok(Recorder { run, started_ms })
    }

    pub fn dir(&self) -> &Path {
        self.run.dir()
    }

    pub fn stop_requested(&self) -> bool {
        self.run.stop_requested()
    }

    /// Adds the new events and replaces the state. A failure is shown and the run goes on.
    pub fn record(&mut self, engine: &mut Engine, status: Status, reason: Option<&str>) {
        if let Err(e) = self.run.append(&engine.take_events()) {
            eprintln!("cannot write events.jsonl: {e}");
        }
        let state = engine.state(self.started_ms, status, reason);
        if let Err(e) = self.run.write_state(&state) {
            eprintln!("cannot write state.json: {e}");
        }
    }
}

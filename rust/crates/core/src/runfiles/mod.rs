//! The files a program writes about its run: `state.json`, `events.jsonl` and the `stop` file.
//! See `docs/bot-files.md`.

mod event;
mod state;

pub use event::{Event, EventKind};
pub use state::{
    BotState, Limit, MarketState, Mode, OpenOrder, Position, Status, StrategyKind, StrategyState,
};

use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::time::Duration;

/// Keeps money and share counts readable in the files.
pub fn round(value: f64) -> f64 {
    let rounded = (value * 1e6).round() / 1e6;
    // Never write "-0.0".
    rounded + 0.0
}

/// The folder of one run: `<runs>/<bot>/<start time>/`.
pub struct Run {
    dir: PathBuf,
    events: File,
}

impl Run {
    pub fn create(runs_dir: &Path, bot: &str, started_ms: i64) -> io::Result<Run> {
        let parent = runs_dir.join(bot);
        fs::create_dir_all(&parent)?;
        // Local time, like the bots written in Python: the names sort together.
        let stamp = chrono::DateTime::from_timestamp_millis(started_ms)
            .unwrap_or_default()
            .with_timezone(&chrono::Local)
            .format("%Y%m%d-%H%M%S")
            .to_string();
        let mut dir = parent.join(&stamp);
        let mut copy = 1;
        while let Err(e) = fs::create_dir(&dir) {
            if e.kind() != io::ErrorKind::AlreadyExists {
                return Err(e);
            }
            copy += 1;
            dir = parent.join(format!("{stamp}-{copy}"));
        }
        let events = OpenOptions::new()
            .create(true)
            .append(true)
            .open(dir.join("events.jsonl"))?;
        Ok(Run { dir, events })
    }

    pub fn dir(&self) -> &Path {
        &self.dir
    }

    /// Writes a temporary file then renames it, so that nobody reads half a file.
    pub fn write_state(&self, state: &BotState) -> io::Result<()> {
        let temporary = self.dir.join("state.json.tmp");
        let target = self.dir.join("state.json");
        fs::write(&temporary, serde_json::to_vec(state)?)?;
        // On Windows the rename fails while another program has the file open.
        let mut tries = 0;
        while let Err(e) = fs::rename(&temporary, &target) {
            tries += 1;
            if tries == 5 {
                return Err(e);
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        Ok(())
    }

    /// Adds one line per event.
    pub fn append(&mut self, events: &[Event]) -> io::Result<()> {
        let mut lines = Vec::new();
        for event in events {
            serde_json::to_writer(&mut lines, event)?;
            lines.push(b'\n');
        }
        self.events.write_all(&lines)
    }

    /// True once someone has created a file named `stop` in the folder.
    pub fn stop_requested(&self) -> bool {
        self.dir.join("stop").exists()
    }
}

#[cfg(test)]
mod tests;

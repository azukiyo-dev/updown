//! The engine together with the tape of everything it is given, when one is asked for.

use std::io;
use std::path::Path;

use updown_core::tape::{Record, Writer};

use crate::sim::{Engine, Input};

pub struct Session {
    pub engine: Engine,
    tape: Option<Writer>,
}

impl Session {
    pub fn new(engine: Engine, tape: Option<&Path>) -> io::Result<Session> {
        // The simulator records the passing of time, so a replay sees the same moments.
        let tape = tape.map(|path| Writer::create(path, true)).transpose()?;
        Ok(Session { engine, tape })
    }

    pub fn handle(&mut self, now_ms: i64, input: Input) {
        if self.tape.is_some() {
            self.write(now_ms, &input.record());
        }
        self.engine.handle(now_ms, input);
    }

    pub fn stop(&mut self, now_ms: i64, reason: &str) {
        self.write(now_ms, &Record::Stop);
        self.flush();
        self.engine.stop(now_ms, reason);
    }

    pub fn flush(&mut self) {
        if let Some(Err(e)) = self.tape.as_mut().map(Writer::flush) {
            self.give_up(e);
        }
    }

    fn write(&mut self, now_ms: i64, record: &Record) {
        if let Some(Err(e)) = self.tape.as_mut().map(|tape| tape.write(now_ms, record)) {
            self.give_up(e);
        }
    }

    /// The run goes on without its tape.
    fn give_up(&mut self, error: io::Error) {
        eprintln!("cannot write the tape, it stops here: {error}");
        self.tape = None;
    }
}

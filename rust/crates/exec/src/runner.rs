//! The life of a program: it reads its inputs until something asks it to stop, then
//! cancels every order. A panic is a reason to stop like the others.

use std::future::Future;
use std::panic::AssertUnwindSafe;
use std::time::Duration;

use futures_util::FutureExt;
use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender};
use tokio::time::{interval, MissedTickBehavior};
use updown_core::clock::now_ms;
use updown_core::runfiles::{Event, EventKind, Run, Status};

use crate::engine::{Engine, Reply, LOSS_REASON};
use crate::exchange::Exchange;
use crate::strategy::{Input, Strategy};

const PANIC_REASON: &str = "an internal error";
const FILES_EVERY: Duration = Duration::from_secs(1);

pub struct Running<S: Strategy, X: Exchange> {
    /// `maker` or `taker`.
    pub bot: &'static str,
    pub engine: Engine<S, X>,
    pub replies: UnboundedReceiver<Reply>,
    pub inputs: UnboundedReceiver<Input<S::Extra>>,
    /// Where the closed markets whose result is wanted go.
    pub lookups: UnboundedSender<String>,
    pub files: Run,
    pub tick: Duration,
}

#[derive(Debug)]
pub struct Outcome {
    pub status: Status,
    pub reason: &'static str,
    /// False when an order may still be on the exchange.
    pub all_cancelled: bool,
}

impl<S: Strategy, X: Exchange> Running<S, X> {
    pub async fn run(mut self, stop: impl Future<Output = &'static str>) -> Outcome {
        let work = AssertUnwindSafe(self.work(stop)).catch_unwind().await;
        let reason = work.unwrap_or(PANIC_REASON);
        let status = if reason == LOSS_REASON || reason == PANIC_REASON {
            Status::Halted
        } else {
            Status::Stopped
        };
        // Said first: cancelling can take a while.
        println!("Stopping ({reason}): cancelling every order.");
        let all_cancelled = self.engine.stop(&mut self.replies).await;
        if !all_cancelled {
            let text = "could not confirm that every order is cancelled";
            self.engine.desk.note(now_ms(), EventKind::Note, text);
        }
        if status == Status::Stopped {
            self.engine.desk.note(now_ms(), EventKind::Stopped, reason);
        }
        self.write(status, Some(reason));
        Outcome {
            status,
            reason,
            all_cancelled,
        }
    }

    async fn work(&mut self, stop: impl Future<Output = &'static str>) -> &'static str {
        tokio::pin!(stop);
        let mut tick = interval(self.tick);
        tick.set_missed_tick_behavior(MissedTickBehavior::Delay);
        let mut second = interval(FILES_EVERY);
        second.set_missed_tick_behavior(MissedTickBehavior::Delay);
        loop {
            tokio::select! {
                reason = &mut stop => return reason,
                Some(reply) = self.replies.recv() => self.engine.reply(reply, now_ms()),
                input = self.inputs.recv() => match input {
                    Some(input) => self.engine.handle(input, now_ms()),
                    None => return "the data feeds stopped",
                },
                _ = tick.tick() => self.engine.handle(Input::Tick, now_ms()),
                _ = second.tick() => {
                    self.write(Status::Running, None);
                    if self.files.stop_requested() {
                        return "stop file";
                    }
                }
            }
            for slug in self.engine.take_lookups() {
                let _ = self.lookups.send(slug);
            }
            if let Some(reason) = self.engine.halted() {
                return reason;
            }
        }
    }

    fn write(&mut self, status: Status, reason: Option<&str>) {
        let events = self.engine.take_events();
        events.iter().for_each(show);
        if let Err(e) = self.files.append(&events) {
            eprintln!("cannot write the events: {e}");
        }
        let state = self.engine.state(self.bot, status, reason, now_ms());
        if let Err(e) = self.files.write_state(&state) {
            eprintln!("cannot write the state: {e}");
        }
    }
}

/// Prints what a person wants to follow. Orders and cancellations are too many.
fn show(event: &Event) {
    let word = match event.kind {
        EventKind::Fill => "fill",
        EventKind::Refused => "refused",
        EventKind::Settled => "settled",
        EventKind::Note => "note",
        _ => return,
    };
    let mut line = word.to_string();
    if let (Some(action), Some(side)) = (event.action, event.side) {
        line += &format!(" {action:?} {side:?}").to_lowercase();
    }
    if let (Some(shares), Some(price)) = (event.shares, event.price) {
        line += &format!(" {shares} at {price}");
    }
    if let Some(profit) = event.profit {
        line += &format!(" profit {profit}");
    }
    if let Some(text) = &event.text {
        line += &format!(": {text}");
    }
    println!("{line}");
}

/// Waits for Ctrl+C or for the system to ask the program to end.
#[cfg(unix)]
pub async fn stop_signal() -> &'static str {
    use tokio::signal::unix::{signal, SignalKind};
    let (Ok(mut end), Ok(mut hang_up)) = (
        signal(SignalKind::terminate()),
        signal(SignalKind::hangup()),
    ) else {
        let _ = tokio::signal::ctrl_c().await;
        return "Ctrl+C";
    };
    tokio::select! {
        _ = tokio::signal::ctrl_c() => "Ctrl+C",
        _ = end.recv() => "the system asked to stop",
        _ = hang_up.recv() => "the terminal was closed",
    }
}

/// Waits for Ctrl+C or for the system to ask the program to end.
#[cfg(windows)]
pub async fn stop_signal() -> &'static str {
    use tokio::signal::windows::{ctrl_break, ctrl_close, ctrl_shutdown};
    let (Ok(mut stop), Ok(mut close), Ok(mut shutdown)) =
        (ctrl_break(), ctrl_close(), ctrl_shutdown())
    else {
        let _ = tokio::signal::ctrl_c().await;
        return "Ctrl+C";
    };
    tokio::select! {
        _ = tokio::signal::ctrl_c() => "Ctrl+C",
        _ = stop.recv() => "Ctrl+Break",
        _ = close.recv() => "the window was closed",
        _ = shutdown.recv() => "the computer is shutting down",
    }
}

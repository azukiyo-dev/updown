//! Splits and merges with real money, done outside the program, one at a time and without
//! holding up the orders. A split counts in the limits before it is asked for. Then the
//! account says what arrived. Paper runs do not come here.

use std::sync::Arc;
use std::time::Duration;

use tokio::time::sleep;
use updown_core::runfiles::EventKind;
use updown_core::{Action, Side};

use super::{Engine, Reply};
use crate::exchange::Exchange;
use crate::gate::{Intent, Kind, Size};
use crate::pairs::{Answer, Change, Pairs};
use crate::strategy::Strategy;

/// Wait after a refused merge before asking again.
const MERGE_RETRY_MS: i64 = 30_000;
/// The account is read this many times until it shows the change.
const LOOKS: u32 = 3;
const LOOK_EVERY: Duration = Duration::from_secs(2);
/// Shares that may be missing from a change the account shows.
const NEARLY: f64 = 0.01;

#[derive(Default)]
pub(super) struct Pairing {
    runner: Option<Arc<dyn Pairs>>,
    /// Market and dollars of a split that waits for its turn.
    wanted: Option<(String, f64)>,
    busy: bool,
    /// The market where a change got no answer: nothing more is tried there.
    blocked: Option<String>,
    merge_after_ms: i64,
}

/// One change sent out.
#[derive(Clone)]
struct Job {
    change: Change,
    market: String,
    ends: i64,
    /// Up first.
    tokens: [String; 2],
    asked: f64,
}

/// What came back of it.
pub struct Changed {
    job: Job,
    answer: Answer,
    /// Shares of Up and of Down in the account afterwards, when it was read.
    account: Option<[f64; 2]>,
}

impl<S: Strategy, X: Exchange> Engine<S, X> {
    /// Splits and merges with real money from now on.
    pub fn set_pairs(&mut self, runner: Arc<dyn Pairs>) {
        self.pairing.runner = Some(runner);
    }

    pub(super) fn can_merge(&self, market: &str, now_ms: i64) -> bool {
        let pairing = &self.pairing;
        self.config.paper
            || (pairing.runner.is_some()
                && pairing.blocked.as_deref() != Some(market)
                && now_ms >= pairing.merge_after_ms)
    }

    /// A market is split once at most, also across restarts.
    pub(super) fn split_real(&mut self, dollars: f64, now_ms: i64) {
        let Some(market) = &self.market else { return };
        let ledger = self.desk.gate.ledger();
        let done = ledger.markets.get(&market.slug).map_or(0.0, |m| m.split);
        if done > 0.0 || self.pairing.blocked.as_ref() == Some(&market.slug) {
            return;
        }
        self.pairing.wanted = Some((market.slug.clone(), dollars));
        self.send_split(now_ms);
    }

    pub(super) fn drop_wanted_split(&mut self) {
        self.pairing.wanted = None;
    }

    pub(super) fn note_unfinished(&mut self, now_ms: i64) {
        if self.pairing.busy {
            let text = "a split or a merge was still running: check your account";
            self.desk.note(now_ms, EventKind::Note, text);
        }
    }

    fn send_split(&mut self, now_ms: i64) {
        if self.pairing.busy || self.pairing.runner.is_none() {
            return;
        }
        let Some((slug, dollars)) = self.pairing.wanted.take() else {
            return;
        };
        let Some(market) = self.market.as_ref().filter(|m| m.slug == slug) else {
            return;
        };
        let job = Job {
            change: Change::Split,
            ends: market.end(),
            tokens: Side::BOTH.map(|side| market.token(side).to_string()),
            market: slug,
            asked: dollars,
        };
        let gate = &mut self.desk.gate;
        match gate.begin_split(&job.market, job.ends, dollars, now_ms) {
            Ok(()) => self.ask(job),
            Err(refusal) => {
                let text = format!("the split was refused: {refusal}");
                self.desk.note(now_ms, EventKind::Refused, text);
            }
        }
    }

    pub(super) fn merge_real(&mut self, at_least: f64, now_ms: i64) {
        let Some(market) = &self.market else { return };
        if self.pairing.busy || !self.can_merge(&market.slug, now_ms) {
            return;
        }
        let tokens = Side::BOTH.map(|side| market.token(side).to_string());
        let free = |token: &String| self.desk.gate.free_shares(token);
        // Whole hundredths, as the command takes them.
        let pairs = (free(&tokens[0]).min(free(&tokens[1])) * 100.0 + 1e-6).floor() / 100.0;
        if pairs < at_least {
            return;
        }
        let job = Job {
            change: Change::Merge,
            market: market.slug.clone(),
            ends: market.end(),
            tokens,
            asked: pairs,
        };
        for token in &job.tokens {
            self.desk.gate.lock(token, pairs);
        }
        self.ask(job);
    }

    fn ask(&mut self, job: Job) {
        let Some(runner) = self.pairing.runner.clone() else {
            return;
        };
        self.pairing.busy = true;
        let exchange = self.exchange.clone();
        let before = job
            .tokens
            .each_ref()
            .map(|token| self.desk.gate.ledger().held(token));
        let lost = Changed {
            job: job.clone(),
            answer: Answer::Unknown("internal error".into()),
            account: None,
        };
        let asked = runner.run(job.change, &job.market, job.asked);
        self.request(
            async move {
                let answer = asked.await;
                let moved = job.asked - NEARLY;
                let account = match (job.change, &answer) {
                    (Change::Split, Answer::Done(_) | Answer::Unknown(_)) => {
                        let shows = |i: usize, now: f64| now - before[i] >= moved;
                        look(exchange.as_ref(), &job.tokens, shows).await
                    }
                    (Change::Merge, Answer::Unknown(_)) => {
                        let shows = |i: usize, now: f64| before[i] - now >= moved;
                        look(exchange.as_ref(), &job.tokens, shows).await
                    }
                    _ => None,
                };
                Reply::Changed(Changed {
                    job,
                    answer,
                    account,
                })
            },
            Reply::Changed(lost),
        );
    }

    pub(super) fn changed(&mut self, changed: Changed, now_ms: i64) {
        self.pairing.busy = false;
        match changed.job.change {
            Change::Split => self.split_answered(changed, now_ms),
            Change::Merge => self.merge_answered(changed, now_ms),
        }
        self.send_split(now_ms);
    }

    fn split_answered(&mut self, changed: Changed, now_ms: i64) {
        let Changed {
            job,
            answer,
            account,
        } = changed;
        let done = match &answer {
            Answer::Refused(why) => {
                self.desk.gate.split_refused(&job.market, job.asked);
                let text = format!("the split was refused: {why}");
                return self.desk.note(now_ms, EventKind::Refused, text);
            }
            Answer::Done(pairs) => pairs.min(job.asked),
            Answer::Unknown(_) => job.asked,
        };
        let [up, down] = Side::BOTH.map(|side| {
            let i = side.index();
            let token = job.tokens[i].clone();
            let known = self.desk.gate.ledger().held(&token);
            let arrived = account.map_or(0.0, |a| (a[i] - known).clamp(0.0, done));
            Intent {
                market: job.market.clone(),
                ends: job.ends,
                token,
                side,
                action: Action::Buy,
                kind: Kind::Rest,
                cents: 50,
                size: Size::Shares(arrived),
            }
        });
        let all = [&up, &down]
            .iter()
            .all(|i| matches!(i.size, Size::Shares(shares) if shares >= done - NEARLY));
        self.desk.gate.split_counted(&up, &down, job.asked, done);
        for intent in [&up, &down] {
            if let Size::Shares(arrived) = intent.size {
                self.found_changed(&intent.token, arrived);
            }
        }
        let text = match answer {
            Answer::Unknown(why) => {
                self.pairing.blocked = Some(job.market);
                format!(
                    "no answer about the split ({why}): it counts as spent and nothing more \
                     is split or merged in this market"
                )
            }
            _ if !all => format!(
                "{done:.2} dollars split into pairs, but the account does not show all of them"
            ),
            _ => format!("{done:.2} dollars split into pairs"),
        };
        self.desk.note(now_ms, EventKind::Note, text);
    }

    fn merge_answered(&mut self, changed: Changed, now_ms: i64) {
        let Changed {
            job,
            answer,
            account,
        } = changed;
        for token in &job.tokens {
            self.desk.gate.unlock(token, job.asked);
        }
        let (kind, text) = match answer {
            Answer::Done(pairs) => {
                let merged = self.merged(&job, pairs.min(job.asked));
                let text = format!("{merged:.2} pairs merged back into dollars");
                (EventKind::Note, text)
            }
            Answer::Refused(why) => {
                self.pairing.merge_after_ms = now_ms + MERGE_RETRY_MS;
                (EventKind::Refused, format!("the merge was refused: {why}"))
            }
            Answer::Unknown(why) => {
                // Only the shares the account no longer shows are taken as merged.
                let held = |i: usize| self.desk.gate.ledger().held(&job.tokens[i]);
                let gone = account.map_or(0.0, |a| {
                    (held(0) - a[0]).min(held(1) - a[1]).clamp(0.0, job.asked)
                });
                if gone > NEARLY {
                    self.merged(&job, gone);
                }
                self.pairing.blocked = Some(job.market.clone());
                let text = format!(
                    "no answer about the merge ({why}): nothing more is split or merged in \
                     this market"
                );
                (EventKind::Note, text)
            }
        };
        self.desk.note(now_ms, kind, text);
    }

    fn merged(&mut self, job: &Job, pairs: f64) -> f64 {
        let merged = self.desk.gate.merge(&job.market, pairs);
        for token in &job.tokens {
            self.found_changed(token, -merged);
        }
        merged
    }

    /// What the wallet held at the start and is not recorded yet knew nothing of this.
    fn found_changed(&mut self, token: &str, shares: f64) {
        if let Some(found) = self.found.get_mut(token) {
            *found = (*found + shares).max(0.0);
        }
    }
}

/// Reads the shares of Up and Down until they show the change, a few times at most.
async fn look<X: Exchange>(
    exchange: &X,
    tokens: &[String; 2],
    shows: impl Fn(usize, f64) -> bool,
) -> Option<[f64; 2]> {
    let mut last = None;
    for attempt in 0..LOOKS {
        if attempt > 0 {
            sleep(LOOK_EVERY).await;
        }
        let up = exchange.holdings(tokens[0].clone()).await;
        let down = exchange.holdings(tokens[1].clone()).await;
        if let (Ok(up), Ok(down)) = (up, down) {
            last = Some([up, down]);
            if shows(0, up) && shows(1, down) {
                break;
            }
        }
    }
    last
}

//! `--tape`: what the public feeds send is also written to a file, for
//! `updown-maker-sim replay`. The account feed never goes through here, so a tape holds no
//! key, owner or address.

use std::path::Path;
use std::time::{Duration, Instant};

use anyhow::{Context, Result};
use tokio::sync::mpsc::{unbounded_channel, UnboundedReceiver, UnboundedSender};
use updown_core::clock::now_ms;
use updown_core::market::Market;
use updown_core::tape::{Record, Writer};
use updown_exec::feeds::Inputs;
use updown_exec::strategy::Input;

const FLUSH_EVERY: Duration = Duration::from_secs(1);

type Line = (i64, Record);

/// Does nothing when no file was asked for.
#[derive(Clone, Default)]
pub struct Tape(Option<UnboundedSender<Line>>);

impl Tape {
    pub fn create(path: Option<&Path>) -> Result<Tape> {
        let Some(path) = path else {
            return Ok(Tape::default());
        };
        // The bot does not record the passing of time: the replay adds it.
        let writer =
            Writer::create(path, false).with_context(|| format!("cannot write {path:?}"))?;
        let (lines, received) = unbounded_channel();
        tokio::spawn(write(writer, received));
        Ok(Tape(Some(lines)))
    }

    pub fn is_on(&self) -> bool {
        self.0.is_some()
    }

    pub fn market(&self, market: &Market) {
        self.add(Record::Market(market.clone()));
    }

    /// Where a feed has to send so that what it sends is written on its way to `inputs`.
    pub fn relay<E: Send + 'static>(&self, inputs: Inputs<E>) -> Inputs<E> {
        if !self.is_on() {
            return inputs;
        }
        self.forward(Some(inputs))
    }

    /// Where a feed sends that is only there for the tape.
    pub fn only<E: Send + 'static>(&self) -> Inputs<E> {
        self.forward(None)
    }

    fn forward<E: Send + 'static>(&self, inputs: Option<Inputs<E>>) -> Inputs<E> {
        let (feed, mut received) = unbounded_channel();
        let tape = self.clone();
        tokio::spawn(async move {
            while let Some(input) = received.recv().await {
                if let Some(record) = record(&input) {
                    tape.add(record);
                }
                if inputs.as_ref().is_some_and(|to| to.send(input).is_err()) {
                    break;
                }
            }
        });
        feed
    }

    fn add(&self, record: Record) {
        if let Some(lines) = &self.0 {
            // Sending only fails once writing has failed, which was already said.
            let _ = lines.send((now_ms(), record));
        }
    }
}

/// The public data among what reaches a bot.
fn record<E>(input: &Input<E>) -> Option<Record> {
    match input {
        Input::Book(message) => Some(Record::Book(message.clone())),
        Input::Oracle(message) => Some(Record::Oracle(*message)),
        Input::Binance(price) => Some(Record::Binance(*price)),
        _ => None,
    }
}

async fn write(mut writer: Writer, mut lines: UnboundedReceiver<Line>) {
    let mut flushed = Instant::now();
    while let Some((at, record)) = lines.recv().await {
        let mut written = writer.write(at, &record);
        if flushed.elapsed() >= FLUSH_EVERY {
            written = written.and_then(|()| writer.flush());
            flushed = Instant::now();
        }
        if let Err(e) = written {
            eprintln!("cannot write the tape, it stops here: {e}");
            return;
        }
    }
    if let Err(e) = writer.flush() {
        eprintln!("cannot write the end of the tape: {e}");
    }
}

#[cfg(test)]
mod tests {
    use std::fs;

    use updown_core::tape::{parse_header, parse_line};
    use updown_exec::exchange::News;

    use super::*;

    #[tokio::test]
    async fn what_the_public_feeds_send_is_written_and_passed_on() {
        let path =
            std::env::temp_dir().join(format!("updown-maker-tape-{}.jsonl", std::process::id()));
        let tape = Tape::create(Some(&path)).unwrap();
        let (bot, mut received) = unbounded_channel::<Input<()>>();
        tape.market(&Market {
            slug: "btc-updown-5m-1800000000".into(),
            asset: "btc".into(),
            minutes: 5,
            start: 1_800_000_000,
            up_token: "up".into(),
            down_token: "down".into(),
            condition_id: "0x01".into(),
        });
        let feed = tape.relay(bot);
        feed.send(Input::Binance(60_000.0)).unwrap();
        feed.send(Input::Tick).unwrap();
        assert!(matches!(received.recv().await, Some(Input::Binance(_))));
        assert!(matches!(received.recv().await, Some(Input::Tick)));
        tape.only::<()>().send(Input::Binance(60_001.0)).unwrap();

        // The other tasks run when this one steps aside.
        drop((feed, tape));
        for _ in 0..100 {
            tokio::task::yield_now().await;
        }
        let text = fs::read_to_string(&path).unwrap();
        let mut lines = text.lines();
        assert_eq!(parse_header(lines.next().unwrap()), Some(false));
        let records: Vec<Record> = lines.map(|l| parse_line(l).unwrap().1).collect();
        assert!(matches!(records[0], Record::Market(_)));
        assert_eq!(
            records[1..],
            [Record::Binance(60_000.0), Record::Binance(60_001.0)]
        );
        assert!(!text.contains("0x01"));
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn without_a_file_the_feeds_send_straight_to_the_bot() {
        let tape = Tape::create(None).unwrap();
        let (bot, _received) = unbounded_channel::<Input<()>>();
        assert!(!tape.is_on());
        assert!(tape.relay(bot.clone()).same_channel(&bot));
    }

    #[test]
    fn news_about_the_account_is_never_written() {
        let news = Input::<()>::News(News::Gone("1".into()));
        assert!(record(&news).is_none());
    }
}

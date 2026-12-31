//! The lines of a tape, changed the way the options ask.

use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Lines};

use anyhow::{bail, Context, Result};
use updown_core::book::{to_cents, Book};
use updown_core::clob::ClobMessage;
use updown_core::tape::{parse_header, parse_line, Record};
use updown_core::Action;

use crate::cli::{ReplayArgs, TakerSide, TradeTime};

pub struct Source {
    lines: Lines<BufReader<File>>,
    /// Whether the passing of time was recorded.
    pub ticks: bool,
    adjust: Adjust,
}

impl Source {
    pub fn open(args: &ReplayArgs) -> Result<Source> {
        let path = &args.tape;
        let file = File::open(path).with_context(|| format!("cannot read {path:?}"))?;
        let mut lines = BufReader::new(file).lines();
        let first = lines.next().transpose()?.unwrap_or_default();
        let Some(ticks) = parse_header(&first) else {
            bail!("{path:?} is not a tape");
        };
        Ok(Source {
            lines,
            ticks,
            adjust: Adjust::new(args.taker_side, args.trade_time),
        })
    }
}

impl Iterator for Source {
    type Item = (i64, Record);

    fn next(&mut self) -> Option<Self::Item> {
        // A line cut short by a program that was killed is left out.
        let (at, mut record) = loop {
            let line = self.lines.next()?.ok()?;
            if let Some(parsed) = parse_line(&line) {
                break parsed;
            }
        };
        self.adjust.apply(&mut record);
        Some((at, record))
    }
}

struct Adjust {
    taker_side: TakerSide,
    trade_time: TradeTime,
    /// The books by token, to tell who took.
    books: HashMap<String, Book>,
}

impl Adjust {
    fn new(taker_side: TakerSide, trade_time: TradeTime) -> Adjust {
        Adjust {
            taker_side,
            trade_time,
            books: HashMap::new(),
        }
    }

    fn apply(&mut self, record: &mut Record) {
        match record {
            Record::Market(_) | Record::Book(ClobMessage::Lost) => self.books.clear(),
            Record::Book(ClobMessage::Snapshot { token, bids, asks }) => {
                let book = self.books.entry(token.clone()).or_default();
                book.snapshot(bids, asks, 1);
            }
            Record::Book(ClobMessage::Change {
                token,
                side,
                price,
                shares,
            }) => {
                let book = self.books.entry(token.clone()).or_default();
                book.change(*side, *price, *shares, 1);
            }
            Record::Book(ClobMessage::Trade {
                token,
                price,
                taker,
                time_ms,
                ..
            }) => {
                let ask = self.books.get(token).and_then(Book::best_ask_cents);
                if let (TakerSide::Book, Some(ask)) = (self.taker_side, ask) {
                    *taker = if to_cents(*price) >= ask {
                        Action::Buy
                    } else {
                        Action::Sell
                    };
                }
                if self.trade_time == TradeTime::Arrival {
                    *time_ms = 0;
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn trade() -> Record {
        Record::Book(ClobMessage::Trade {
            token: "up".into(),
            price: 0.45,
            shares: 5.0,
            taker: Action::Sell,
            time_ms: 7,
        })
    }

    #[test]
    fn the_taker_and_the_time_of_a_trade_can_be_worked_out_again() {
        let mut same = Adjust::new(TakerSide::Recorded, TradeTime::Exchange);
        let mut again = Adjust::new(TakerSide::Book, TradeTime::Arrival);
        let mut book = Record::Book(ClobMessage::Snapshot {
            token: "up".into(),
            bids: vec![(0.40, 5.0)],
            asks: vec![(0.45, 5.0)],
        });
        same.apply(&mut book);
        again.apply(&mut book);

        let mut kept = trade();
        same.apply(&mut kept);
        assert_eq!(kept, trade());

        let mut changed = trade();
        again.apply(&mut changed);
        let Record::Book(ClobMessage::Trade { taker, time_ms, .. }) = changed else {
            panic!("not a trade");
        };
        // At the best ask: a buyer took.
        assert_eq!((taker, time_ms), (Action::Buy, 0));
    }
}

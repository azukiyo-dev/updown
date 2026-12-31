//! A tape is what a program received from the public feeds, one JSON object per line, so
//! that it can be played again. Only public market data goes in: never a key, an owner or
//! an address.

use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::Path;

use serde_json::{json, Value};

use crate::clob::ClobMessage;
use crate::market::Market;
use crate::oracle::OracleMessage;
use crate::{Action, Side};

const VERSION: u64 = 1;

#[derive(Clone, Debug, PartialEq)]
pub enum Record {
    /// A new market opens. Its condition id is not written.
    Market(Market),
    Book(ClobMessage),
    Oracle(OracleMessage),
    /// A Binance price.
    Binance(f64),
    /// The official result of a market.
    Winner {
        slug: String,
        side: Side,
    },
    /// Time passed.
    Tick,
    /// The program stopped here.
    Stop,
}

/// The first line. `ticks` is false when the program that wrote the tape did not record the
/// passing of time.
pub fn header(ticks: bool) -> String {
    json!({"updown_tape": VERSION, "ticks": ticks}).to_string()
}

/// Reads the first line: whether the tape has ticks, or `None` when it is not a tape.
pub fn parse_header(text: &str) -> Option<bool> {
    let value: Value = serde_json::from_str(text).ok()?;
    (value["updown_tape"].as_u64()? == VERSION).then(|| value["ticks"].as_bool())?
}

pub fn line(time_ms: i64, record: &Record) -> String {
    let (name, body) = match record {
        Record::Market(m) => (
            "market",
            json!({"slug": m.slug, "asset": m.asset, "minutes": m.minutes, "start": m.start,
                   "up": m.up_token, "down": m.down_token}),
        ),
        Record::Book(ClobMessage::Snapshot { token, bids, asks }) => {
            ("book", json!({"token": token, "bids": bids, "asks": asks}))
        }
        Record::Book(ClobMessage::Change {
            token,
            side,
            price,
            shares,
        }) => (
            "change",
            json!({"token": token, "side": side, "price": price, "size": shares}),
        ),
        Record::Book(ClobMessage::Trade {
            token,
            price,
            shares,
            taker,
            time_ms,
        }) => (
            "trade",
            json!({"token": token, "price": price, "size": shares, "taker": taker,
                   "time": time_ms}),
        ),
        Record::Book(ClobMessage::Lost) => ("lost", Value::Bool(true)),
        Record::Oracle(OracleMessage::Price { time_ms, value }) => {
            ("oracle", json!({"time": time_ms, "price": value}))
        }
        Record::Oracle(OracleMessage::Average { time_ms, value }) => {
            ("average", json!({"time": time_ms, "price": value}))
        }
        Record::Binance(price) => ("binance", json!(price)),
        Record::Winner { slug, side } => ("winner", json!({"slug": slug, "side": side})),
        Record::Tick => ("tick", Value::Bool(true)),
        Record::Stop => ("stop", Value::Bool(true)),
    };
    format!("{{\"t\":{time_ms},\"{name}\":{body}}}")
}

pub fn parse_line(text: &str) -> Option<(i64, Record)> {
    let value: Value = serde_json::from_str(text).ok()?;
    let time_ms = value["t"].as_i64()?;
    let (name, body) = value.as_object()?.iter().find(|(name, _)| *name != "t")?;
    Some((time_ms, record(name, body)?))
}

fn record(name: &str, body: &Value) -> Option<Record> {
    let text = |key: &str| body[key].as_str().map(String::from);
    let number = |key: &str| body[key].as_f64();
    let time = |key: &str| body[key].as_i64();
    let action = |key: &str| serde_json::from_value::<Action>(body[key].clone()).ok();
    let levels = |key: &str| serde_json::from_value::<Vec<(f64, f64)>>(body[key].clone()).ok();
    Some(match name {
        "market" => Record::Market(Market {
            slug: text("slug")?,
            asset: text("asset")?,
            minutes: u32::try_from(body["minutes"].as_u64()?).ok()?,
            start: time("start")?,
            up_token: text("up")?,
            down_token: text("down")?,
            condition_id: String::new(),
        }),
        "book" => Record::Book(ClobMessage::Snapshot {
            token: text("token")?,
            bids: levels("bids")?,
            asks: levels("asks")?,
        }),
        "change" => Record::Book(ClobMessage::Change {
            token: text("token")?,
            side: action("side")?,
            price: number("price")?,
            shares: number("size")?,
        }),
        "trade" => Record::Book(ClobMessage::Trade {
            token: text("token")?,
            price: number("price")?,
            shares: number("size")?,
            taker: action("taker")?,
            time_ms: time("time")?,
        }),
        "lost" => Record::Book(ClobMessage::Lost),
        "oracle" => Record::Oracle(OracleMessage::Price {
            time_ms: time("time")?,
            value: number("price")?,
        }),
        "average" => Record::Oracle(OracleMessage::Average {
            time_ms: time("time")?,
            value: number("price")?,
        }),
        "binance" => Record::Binance(body.as_f64()?),
        "winner" => Record::Winner {
            slug: text("slug")?,
            side: serde_json::from_value(body["side"].clone()).ok()?,
        },
        "tick" => Record::Tick,
        "stop" => Record::Stop,
        _ => return None,
    })
}

/// Writes a tape into a file.
pub struct Writer {
    out: BufWriter<File>,
}

impl Writer {
    /// A new file, replacing one of the same name.
    pub fn create(path: &Path, ticks: bool) -> io::Result<Writer> {
        if let Some(folder) = path.parent().filter(|f| !f.as_os_str().is_empty()) {
            fs::create_dir_all(folder)?;
        }
        let mut out = BufWriter::new(File::create(path)?);
        writeln!(out, "{}", header(ticks))?;
        Ok(Writer { out })
    }

    pub fn write(&mut self, time_ms: i64, record: &Record) -> io::Result<()> {
        writeln!(self.out, "{}", line(time_ms, record))
    }

    pub fn flush(&mut self) -> io::Result<()> {
        self.out.flush()
    }
}

#[cfg(test)]
mod tests;

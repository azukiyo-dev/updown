//! Places the orders of a real run on the books of its tape, and compares what the fill
//! model gives them with what they got.

use std::cell::Cell;
use std::collections::{BTreeSet, HashMap};
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::mem;
use std::path::Path;

use anyhow::{bail, Context, Result};
use serde_json::Value;
use updown_core::book::{to_cents, Book};
use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::tape::Record;
use updown_core::{Action, Side};

use super::source::Source;
use crate::cli::ReplayArgs;
use crate::sim::{mirrored_levels, shown, Model, Orders};

/// A replayed fill and a real one this close in time can be the same.
const MATCH_WITHIN_MS: i64 = 1_500;
/// A refusal is about an order placed at most this long before.
const REFUSED_WITHIN_MS: i64 = 10_000;
/// Fills listed for each kind of difference.
const LISTED: usize = 20;

#[derive(Clone, Copy, PartialEq)]
enum Kind {
    Order,
    Cancel,
    Refused,
}

/// One order or one fill of the journal or of the replay.
#[derive(Clone, Debug, PartialEq)]
struct Deal {
    time: i64,
    market: String,
    side: Side,
    action: Action,
    cents: i64,
    shares: f64,
}

#[derive(Default)]
struct Journal {
    steps: Vec<(Kind, Deal)>,
    fills: Vec<Deal>,
    /// Orders given in dollars: they take at once, which the replay does not do.
    skipped: usize,
    /// From when a market no longer counts: the bot had no money left for its orders.
    cuts: HashMap<String, i64>,
}

impl Journal {
    fn counts(&self, deal: &Deal) -> bool {
        self.cuts
            .get(&deal.market)
            .is_none_or(|&cut| deal.time < cut)
    }
}

fn lacks_money(reason: &str) -> bool {
    let reason = reason.to_ascii_lowercase();
    reason.contains("not enough balance") || reason.contains("insufficient")
}

fn read(path: &Path, shift_ms: i64, cancel_shift_ms: i64) -> Result<Journal> {
    let file = File::open(path).with_context(|| format!("cannot read {path:?}"))?;
    let mut journal = Journal::default();
    let mut strategies = BTreeSet::new();
    for line in BufReader::new(file).lines() {
        let Ok(event) = serde_json::from_str::<Value>(&line?) else {
            continue;
        };
        let kind = match event["kind"].as_str() {
            Some("order") => Some(Kind::Order),
            Some("cancel") => Some(Kind::Cancel),
            Some("refused") => Some(Kind::Refused),
            Some("fill") => None,
            _ => continue,
        };
        let side = serde_json::from_value::<Side>(event["side"].clone());
        let action = serde_json::from_value::<Action>(event["action"].clone());
        let (Ok(side), Ok(action), Some(time), Some(price), Some(market)) = (
            side,
            action,
            event["time"].as_i64(),
            event["price"].as_f64(),
            event["market"].as_str(),
        ) else {
            continue;
        };
        let Some(shares) = event["shares"].as_f64() else {
            journal.skipped += usize::from(kind == Some(Kind::Order));
            continue;
        };
        if let Some(strategy) = event["strategy"].as_str() {
            strategies.insert(strategy.to_string());
        }
        let mut deal = Deal {
            time,
            market: market.to_string(),
            side,
            action,
            cents: to_cents(price),
            shares,
        };
        match kind {
            Some(kind) => {
                deal.time += shift_ms;
                if kind == Kind::Refused && event["text"].as_str().is_some_and(lacks_money) {
                    let cut = journal.cuts.entry(deal.market.clone()).or_insert(deal.time);
                    *cut = (*cut).min(deal.time);
                }
                if kind == Kind::Cancel {
                    deal.time += cancel_shift_ms;
                }
                journal.steps.push((kind, deal));
            }
            None => journal.fills.push(deal),
        }
    }
    if strategies.len() > 1 {
        bail!("the journal holds several strategies: give the journal of one real run");
    }
    journal.steps.sort_by_key(|(_, deal)| deal.time);
    Ok(journal)
}

/// The exchange as the fill model sees it, for orders that come from a journal.
struct Exchange {
    market: Option<Market>,
    books: [Book; 2],
    orders: Orders,
    refusal: bool,
    fills: Vec<Deal>,
    placed: usize,
}

impl Exchange {
    fn new(model: Model, refusal: bool) -> Exchange {
        // An order is written when it is sent and a cancellation once it is confirmed.
        let model = Model {
            send_ms: 0,
            live_ms: model.send_ms + model.live_ms,
            cancel_ms: 0,
            ..model
        };
        Exchange {
            market: None,
            books: Default::default(),
            orders: Orders::with_model(model),
            refusal,
            fills: Vec::new(),
            placed: 0,
        }
    }

    fn step(&mut self, kind: Kind, deal: &Deal) {
        let same_market = self.market.as_ref().is_some_and(|m| m.slug == deal.market);
        if !same_market {
            return;
        }
        let Deal {
            time,
            side,
            action,
            cents,
            shares,
            ..
        } = *deal;
        match kind {
            Kind::Order => {
                let shown = shown(&self.books, side, action, cents);
                self.orders.place(side, action, cents, shares, shown, time);
                self.placed += 1;
            }
            Kind::Cancel | Kind::Refused => {
                let same = self
                    .orders
                    .resting()
                    .filter(|o| o.side == side && o.action == action && o.cents == cents);
                let decided = same.map(|o| o.decided_ms);
                // A cancellation is for the oldest such order, a refusal for the newest.
                let target = if kind == Kind::Cancel {
                    decided.min()
                } else {
                    decided.max().filter(|at| time - at <= REFUSED_WITHIN_MS)
                };
                let done = Cell::new(false);
                self.orders.cancel(time, |o| {
                    o.side == side
                        && o.action == action
                        && o.cents == cents
                        && Some(o.decided_ms) == target
                        && !done.replace(true)
                });
            }
        }
    }

    fn record(&mut self, now_ms: i64, record: Record) {
        match record {
            Record::Market(market) => {
                if self.market.as_ref().is_none_or(|m| m.slug != market.slug) {
                    self.books = Default::default();
                    self.orders.clear();
                    self.market = Some(market);
                }
            }
            Record::Book(message) => self.book(now_ms, message),
            _ => {}
        }
    }

    fn book(&mut self, now_ms: i64, message: ClobMessage) {
        let Some(market) = &self.market else {
            return;
        };
        match message {
            ClobMessage::Snapshot { token, bids, asks } => {
                let Some(side) = market.side_of(&token) else {
                    return;
                };
                self.books[side.index()].snapshot(&bids, &asks, now_ms);
            }
            ClobMessage::Change {
                token,
                side: action,
                price,
                shares,
            } => {
                let Some(side) = market.side_of(&token) else {
                    return;
                };
                self.books[side.index()].change(action, price, shares, now_ms);
                for (action, side, cents) in mirrored_levels(side, action, to_cents(price)) {
                    let shown = shown(&self.books, side, action, cents);
                    self.orders.shorten_queue(side, action, cents, shown);
                }
            }
            ClobMessage::Trade {
                token,
                price,
                shares,
                taker,
                time_ms,
            } => {
                let Some(side) = market.side_of(&token) else {
                    return;
                };
                let at = if time_ms > 0 { time_ms } else { now_ms };
                let fills = self
                    .orders
                    .on_trade(side, to_cents(price), shares, taker, at);
                self.fills.extend(fills.into_iter().map(|fill| Deal {
                    time: now_ms,
                    market: market.slug.clone(),
                    side: fill.side,
                    action: fill.action,
                    cents: fill.cents,
                    shares: fill.shares,
                }));
                return;
            }
            ClobMessage::Lost => {
                self.books = Default::default();
                return;
            }
        }
        if self.refusal {
            for side in Side::BOTH {
                let book = &self.books[side.index()];
                let (bid, ask) = (book.best_bid_cents(), book.best_ask_cents());
                self.orders.refuse_crossing(side, bid, ask, now_ms);
            }
        }
        self.orders.purge(now_ms);
    }
}

/// The shares of each list that have no counterpart in the other.
fn unmatched(real: &[Deal], replayed: &[Deal]) -> (Vec<Deal>, Vec<Deal>) {
    let mut left: Vec<Deal> = replayed.to_vec();
    let mut missed = Vec::new();
    for fill in real {
        let mut wanted = fill.clone();
        for other in &mut left {
            let same = other.market == wanted.market
                && other.side == wanted.side
                && other.action == wanted.action
                && other.cents == wanted.cents
                && (other.time - wanted.time).abs() <= MATCH_WITHIN_MS;
            if same {
                let shares = wanted.shares.min(other.shares);
                wanted.shares -= shares;
                other.shares -= shares;
            }
        }
        if wanted.shares > 1e-6 {
            missed.push(wanted);
        }
    }
    left.retain(|fill| fill.shares > 1e-6);
    (missed, left)
}

pub fn compare(args: &ReplayArgs, source: Source, path: &Path) -> Result<String> {
    let mut journal = read(path, args.shift_ms, args.cancel_shift_ms)?;
    let mut exchange = Exchange::new(args.model(), !args.no_refusal);
    let mut steps = journal.steps.iter().peekable();
    for (now_ms, record) in source {
        while let Some((kind, deal)) = steps.next_if(|(_, deal)| deal.time <= now_ms) {
            exchange.step(*kind, deal);
        }
        exchange.record(now_ms, record);
    }
    let mut fills = mem::take(&mut journal.fills);
    fills.retain(|fill| journal.counts(fill));
    journal.fills = fills;
    exchange.fills.retain(|fill| journal.counts(fill));
    Ok(report(&journal, &exchange))
}

fn total(fills: &[Deal]) -> f64 {
    fills.iter().map(|f| f.shares).sum()
}

/// Shares and average price in cents of one side and direction.
fn average(fills: &[Deal], side: Side, action: Action) -> Option<(f64, f64)> {
    let same = fills
        .iter()
        .filter(|f| f.side == side && f.action == action);
    let (shares, cents) = same.fold((0.0, 0.0), |(shares, cents), f| {
        (shares + f.shares, cents + f.shares * f.cents as f64)
    });
    (shares > 0.0).then(|| (shares, cents / shares))
}

fn report(journal: &Journal, exchange: &Exchange) -> String {
    let (real, replayed) = (&journal.fills, &exchange.fills);
    let (missed, extra) = unmatched(real, replayed);
    let mut report = format!(
        "{} orders of the journal placed on the tape, {} given in dollars left out.\n",
        exchange.placed, journal.skipped
    );
    if !journal.cuts.is_empty() {
        let cuts = journal.cuts.len();
        report += &format!("Markets cut at a refusal for lack of money: {cuts}\n");
    }
    report.push('\n');
    let row = |name: &str, a: String, b: String| format!("{name:<20} {a:>18} {b:>18}\n");
    report += &row("", "real".into(), "replay".into());
    report += &row("fills", real.len().to_string(), replayed.len().to_string());
    let shares = |fills| format!("{:.2}", total(fills));
    report += &row("shares", shares(real), shares(replayed));
    for side in Side::BOTH {
        for (action, word) in [(Action::Buy, "bought"), (Action::Sell, "sold")] {
            let show = |fills| match average(fills, side, action) {
                Some((shares, cents)) => format!("{shares:.2} at {cents:.1} c"),
                None => "-".into(),
            };
            let name = format!("{side:?} {word}");
            report += &row(&name, show(real), show(replayed));
        }
    }
    let pair = |fills| match (
        average(fills, Side::Up, Action::Buy),
        average(fills, Side::Down, Action::Buy),
    ) {
        (Some((_, up)), Some((_, down))) => format!("{:.1} c", up + down),
        _ => "-".into(),
    };
    report += &row("a pair bought costs", pair(real), pair(replayed));

    let share = |part: f64, whole: f64| {
        let percent = if whole > 0.0 {
            format!("{:.0}%", 100.0 * part / whole)
        } else {
            "-".into()
        };
        format!("{part:.2} of {whole:.2} ({percent})\n")
    };
    report += "\nReal shares that the replay also filled: ";
    report += &share(total(real) - total(&missed), total(real));
    report += "Replayed shares that were filled for real: ";
    report += &share(total(replayed) - total(&extra), total(replayed));
    report += &listed("Only real", &missed);
    report += &listed("Only in the replay", &extra);
    report
}

fn listed(title: &str, fills: &[Deal]) -> String {
    if fills.is_empty() {
        return String::new();
    }
    let mut text = format!("\n{title} ({}):\n", fills.len());
    for f in fills.iter().take(LISTED) {
        // The slug ends with the start of the market, in seconds.
        let start = f
            .market
            .rsplit('-')
            .next()
            .and_then(|s| s.parse::<i64>().ok());
        let into = (f.time - start.map_or(0, |s| s * 1000)) as f64 / 1000.0;
        let line = format!(
            "  {} at {into:.1} s: {:?} {:?} {:.2} at {} c",
            f.market, f.action, f.side, f.shares, f.cents
        );
        text += &line.replace("Buy", "buy").replace("Sell", "sell");
        text.push('\n');
    }
    if fills.len() > LISTED {
        text += &format!("  and {} more\n", fills.len() - LISTED);
    }
    text
}

#[cfg(test)]
mod tests;

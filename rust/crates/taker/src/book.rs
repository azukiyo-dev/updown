//! The books with the time the exchange gives each message, which the model reads.

use serde_json::Value;
use updown_core::book::Book;
use updown_core::json::{number, text};
use updown_core::{Action, Side};

/// What one message says about one token.
#[derive(Clone, Debug, PartialEq)]
pub enum BookEvent {
    Photo {
        side: Side,
        time_s: f64,
        bids: Vec<(f64, f64)>,
        asks: Vec<(f64, f64)>,
    },
    Changes {
        side: Side,
        time_s: f64,
        /// Entries about this token, readable or not.
        entries: usize,
        /// `(side of the book, price, new size)`. `Action::Buy` is the bid side.
        changes: Vec<(Action, f64, f64)>,
        /// Best bid and ask after the message, when the exchange says them.
        best: Option<(f64, f64)>,
    },
}

/// Reads one message of the market socket. `tokens` are Up and Down.
pub fn read(message: &str, tokens: [&str; 2]) -> Vec<BookEvent> {
    let Ok(root) = serde_json::from_str::<Value>(message) else {
        return Vec::new();
    };
    let events = match root {
        Value::Array(events) => events,
        event => vec![event],
    };
    let mut out = Vec::new();
    for event in &events {
        let Some(time_s) = number(&event["timestamp"]).map(|ms| ms / 1000.0) else {
            continue;
        };
        for (side, token) in Side::BOTH.into_iter().zip(tokens) {
            if event["bids"].is_array() && event["asks"].is_array() {
                if text(event, "asset_id") == token {
                    out.push(BookEvent::Photo {
                        side,
                        time_s,
                        bids: levels(&event["bids"]),
                        asks: levels(&event["asks"]),
                    });
                }
            } else if let Some(entries) = event["price_changes"].as_array() {
                out.extend(changes(side, time_s, entries, token));
            }
        }
    }
    out
}

fn levels(value: &Value) -> Vec<(f64, f64)> {
    value
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|level| Some((number(&level["price"])?, number(&level["size"])?)))
        .collect()
}

fn changes(side: Side, time_s: f64, list: &[Value], token: &str) -> Option<BookEvent> {
    let mine = list.iter().filter(|c| text(c, "asset_id") == token);
    let (mut entries, mut changes, mut best) = (0, Vec::new(), None);
    for entry in mine {
        entries += 1;
        // No size means that the level is gone.
        let size = match &entry["size"] {
            Value::Null => Some(0.0),
            Value::String(s) if s.is_empty() => Some(0.0),
            value => number(value),
        };
        if let (Some(price), Some(size)) = (number(&entry["price"]), size) {
            let action = if text(entry, "side") == "BUY" {
                Action::Buy
            } else {
                Action::Sell
            };
            changes.push((action, price, size));
        }
        if let (Some(bid), Some(ask)) = (number(&entry["best_bid"]), number(&entry["best_ask"])) {
            best = Some((bid, ask));
        }
    }
    (entries > 0).then_some(BookEvent::Changes {
        side,
        time_s,
        entries,
        changes,
        best,
    })
}

/// The book of one token and the latest time the exchange gave it.
#[derive(Default)]
pub struct TokenBook {
    pub book: Book,
    pub time_s: f64,
    /// A photo of the whole book has arrived.
    pub ready: bool,
}

impl TokenBook {
    /// Returns false when the message changed nothing.
    pub fn apply(&mut self, event: &BookEvent) -> bool {
        match event {
            BookEvent::Photo {
                time_s, bids, asks, ..
            } => {
                self.book.snapshot(bids, asks, 1);
                self.ready = true;
                self.time_s = self.time_s.max(*time_s);
            }
            BookEvent::Changes {
                time_s, changes, ..
            } => {
                if changes.is_empty() {
                    return false;
                }
                for &(action, price, size) in changes {
                    self.book.change(action, price, size, 1);
                }
                self.time_s = self.time_s.max(*time_s);
            }
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_token_keeps_its_own_entries() {
        let message = r#"{"event_type":"price_change","timestamp":"1791850518489","price_changes":[
            {"asset_id":"A","price":"0.7","size":"0","side":"SELL","best_bid":"0.69","best_ask":"0.71"},
            {"asset_id":"B","price":"0.3","size":"5","side":"BUY"},
            {"asset_id":"A","price":"","size":"5","side":"BUY"}]}"#;
        let events = read(message, ["A", "B"]);
        assert_eq!(
            events[0],
            BookEvent::Changes {
                side: Side::Up,
                time_s: 1791850518.489,
                entries: 2,
                changes: vec![(Action::Sell, 0.7, 0.0)],
                best: Some((0.69, 0.71)),
            }
        );
        assert!(matches!(
            events[1],
            BookEvent::Changes {
                side: Side::Down,
                entries: 1,
                best: None,
                ..
            }
        ));
    }

    #[test]
    fn a_photo_replaces_the_book_and_trades_are_ignored() {
        let photo = r#"[{"event_type":"book","asset_id":"B","timestamp":"2000","bids":[{"price":"0.4","size":"5"}],"asks":[{"price":"0.45","size":"7"}]}]"#;
        let events = read(photo, ["A", "B"]);
        let mut book = TokenBook::default();
        assert!(book.apply(&events[0]));
        assert!(book.ready);
        assert_eq!(
            (book.time_s, book.book.best_ask()),
            (2.0, Some((0.45, 7.0)))
        );
        let trade = r#"{"event_type":"last_trade_price","asset_id":"A","timestamp":"2000","price":"0.5","size":"1","side":"BUY"}"#;
        assert!(read(trade, ["A", "B"]).is_empty());
    }
}

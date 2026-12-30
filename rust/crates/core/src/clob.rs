//! The market websocket of the exchange: book snapshots, book changes and public trades.

use std::time::Duration;

use serde_json::{json, Value};

use crate::json::{number, text};
use crate::ws::{self, Feed, Signal};
use crate::Action;

#[derive(Clone, Debug, PartialEq)]
pub enum ClobMessage {
    Snapshot {
        token: String,
        bids: Vec<(f64, f64)>,
        asks: Vec<(f64, f64)>,
    },
    /// The new size of one level. `Action::Buy` is the bid side.
    Change {
        token: String,
        side: Action,
        price: f64,
        shares: f64,
    },
    Trade {
        token: String,
        price: f64,
        shares: f64,
        /// What the one who took the order did.
        taker: Action,
        /// Time of the trade at the exchange, 0 when it does not say.
        time_ms: i64,
    },
    /// The connection dropped: the books are no longer up to date.
    Lost,
}

pub fn subscribe_message(tokens: &[String]) -> String {
    json!({"assets_ids": tokens, "type": "market"}).to_string()
}

/// Reads one message of the socket. It may hold several events.
pub fn parse(message: &str) -> Vec<ClobMessage> {
    let mut out = Vec::new();
    let Ok(root) = serde_json::from_str::<Value>(message) else {
        return out;
    };
    let events = match root {
        Value::Array(events) => events,
        event => vec![event],
    };
    for event in &events {
        let token = text(event, "asset_id");
        match text(event, "event_type") {
            "book" if !token.is_empty() => out.push(ClobMessage::Snapshot {
                token: token.into(),
                bids: levels(&event["bids"]),
                asks: levels(&event["asks"]),
            }),
            "price_change" => {
                // Today each entry names its own token. Older messages name it once.
                let own = event["price_changes"].as_array().into_iter().flatten();
                out.extend(own.filter_map(|c| change(c, text(c, "asset_id"))));
                let shared = event["changes"].as_array().into_iter().flatten();
                out.extend(shared.filter_map(|c| change(c, token)));
            }
            "last_trade_price" => out.extend(trade(event, token)),
            _ => {}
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

fn action(side: &str) -> Option<Action> {
    if side.eq_ignore_ascii_case("buy") {
        Some(Action::Buy)
    } else if side.eq_ignore_ascii_case("sell") {
        Some(Action::Sell)
    } else {
        None
    }
}

fn change(entry: &Value, token: &str) -> Option<ClobMessage> {
    let price = number(&entry["price"]).filter(|p| *p > 0.0)?;
    (!token.is_empty()).then_some(())?;
    Some(ClobMessage::Change {
        token: token.into(),
        side: action(text(entry, "side"))?,
        price,
        shares: number(&entry["size"])?,
    })
}

fn trade(event: &Value, token: &str) -> Option<ClobMessage> {
    (!token.is_empty()).then_some(())?;
    Some(ClobMessage::Trade {
        token: token.into(),
        price: number(&event["price"]).filter(|p| *p > 0.0)?,
        shares: number(&event["size"]).filter(|s| *s > 0.0)?,
        taker: action(text(event, "side"))?,
        time_ms: number(&event["timestamp"]).unwrap_or(0.0) as i64,
    })
}

/// Follows the books of these tokens until `on` returns false.
pub async fn run(url: String, tokens: Vec<String>, mut on: impl FnMut(ClobMessage) -> bool + Send) {
    let feed = Feed {
        name: "book",
        url,
        subscribe: vec![subscribe_message(&tokens)],
        ping_text: Some("PING"),
        ping_every: Duration::from_secs(10),
        silence: Duration::from_secs(45),
    };
    ws::run(feed, |signal| match signal {
        Signal::Text(message) => parse(message).into_iter().all(&mut on),
        Signal::Lost => on(ClobMessage::Lost),
    })
    .await;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_book_message_is_a_snapshot() {
        let message = r#"[{"event_type":"book","asset_id":"11","bids":[{"price":"0.40","size":"5"}],"asks":[{"price":"0.45","size":"7.5"}]}]"#;
        assert_eq!(
            parse(message),
            vec![ClobMessage::Snapshot {
                token: "11".into(),
                bids: vec![(0.40, 5.0)],
                asks: vec![(0.45, 7.5)],
            }]
        );
    }

    #[test]
    fn each_price_change_entry_keeps_its_own_token() {
        let message = r#"{"event_type":"price_change","price_changes":[
            {"asset_id":"11","price":"0.98","size":"773.19","side":"BUY"},
            {"asset_id":"22","price":"0.02","size":"0","side":"SELL"},
            {"asset_id":"","price":"0.5","size":"1","side":"BUY"},
            {"asset_id":"11","price":"0","size":"1","side":"BUY"}]}"#;
        let changes = parse(message);
        assert_eq!(changes.len(), 2);
        assert_eq!(
            changes[1],
            ClobMessage::Change {
                token: "22".into(),
                side: Action::Sell,
                price: 0.02,
                shares: 0.0,
            }
        );
    }

    #[test]
    fn the_older_change_format_uses_the_token_of_the_message() {
        let message = r#"{"event_type":"price_change","asset_id":"11","changes":[{"price":"0.55","size":"10","side":"SELL"}]}"#;
        assert!(matches!(
            &parse(message)[0],
            ClobMessage::Change { token, side: Action::Sell, .. } if token == "11"
        ));
    }

    #[test]
    fn a_trade_keeps_who_took_and_when() {
        let message = r#"{"event_type":"last_trade_price","asset_id":"11","price":"0.37","size":"3.5","side":"BUY","timestamp":"1800000000153"}"#;
        assert_eq!(
            parse(message),
            vec![ClobMessage::Trade {
                token: "11".into(),
                price: 0.37,
                shares: 3.5,
                taker: Action::Buy,
                time_ms: 1_800_000_000_153,
            }]
        );
    }

    #[test]
    fn noise_is_ignored() {
        assert!(parse("PONG").is_empty());
        assert!(parse(r#"{"event_type":"tick_size_change","asset_id":"11"}"#).is_empty());
    }
}

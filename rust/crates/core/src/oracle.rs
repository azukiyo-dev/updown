//! The live data socket of the exchange: the oracle price of an asset and the official
//! 60 second average that decides the result of the markets.

use std::time::Duration;

use serde_json::{json, Value};

use crate::json::{number, text};
use crate::ws::{self, Feed, Signal};

const PRICE_TOPIC: &str = "crypto_prices_chainlink";
const AVERAGE_TOPIC: &str = "crypto_prices_twap_sixty";

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum OracleMessage {
    Price { time_ms: i64, value: f64 },
    Average { time_ms: i64, value: f64 },
}

/// Older than this, a price is part of the history sent after a connection.
const HISTORY_AGE_MS: i64 = 5_000;

/// The time to file a price under: when it arrived, or its own time if it is history.
pub fn seen_at(time_ms: i64, arrived_ms: i64) -> i64 {
    if time_ms > 0 && arrived_ms - time_ms > HISTORY_AGE_MS {
        time_ms
    } else {
        arrived_ms
    }
}

pub fn symbol(asset: &str) -> String {
    format!("{asset}/usd")
}

/// One message per topic: the service refuses a batch, and no filter on the symbol because a
/// second subscription to a topic replaces the first one.
pub fn subscribe_messages() -> Vec<String> {
    [PRICE_TOPIC, AVERAGE_TOPIC]
        .map(|topic| {
            json!({"action": "subscribe", "subscriptions": [{"topic": topic, "type": "update"}]})
                .to_string()
        })
        .to_vec()
}

/// Reads one message and keeps what is about `asset`.
pub fn parse(message: &str, asset: &str) -> Vec<OracleMessage> {
    let Ok(root) = serde_json::from_str::<Value>(message) else {
        return Vec::new();
    };
    let average = match text(&root, "topic") {
        AVERAGE_TOPIC => true,
        PRICE_TOPIC => false,
        _ => return Vec::new(),
    };
    let payload = &root["payload"];
    // A payload is one value, a list of values, or a history under `data`.
    let entries: Vec<&Value> = match (payload.as_array(), payload["data"].as_array()) {
        (Some(list), _) | (None, Some(list)) => list.iter().collect(),
        (None, None) => vec![payload],
    };
    let wanted = symbol(asset);
    entries
        .into_iter()
        .filter_map(|entry| {
            let field = |key: &str| entry.get(key).or_else(|| payload.get(key));
            if field("symbol").and_then(Value::as_str) != Some(wanted.as_str()) {
                return None;
            }
            let window = field("windowSeconds").or_else(|| field("window_s"));
            if average && window.and_then(number).is_some_and(|w| w != 60.0) {
                return None;
            }
            let value = number(entry.get("value")?).filter(|v| *v > 0.0)?;
            let time_ms = number(entry.get("timestamp")?)? as i64;
            Some(if average {
                OracleMessage::Average { time_ms, value }
            } else {
                OracleMessage::Price { time_ms, value }
            })
        })
        .collect()
}

/// Follows the oracle of one asset until `on` returns false.
pub async fn run(url: String, asset: String, mut on: impl FnMut(OracleMessage) -> bool + Send) {
    let feed = Feed {
        name: "oracle",
        url,
        subscribe: subscribe_messages(),
        ping_text: Some("PING"),
        ping_every: Duration::from_secs(5),
        silence: Duration::from_secs(15),
    };
    ws::run(feed, |signal| match signal {
        Signal::Text(message) => parse(message, &asset).into_iter().all(&mut on),
        Signal::Lost => true,
    })
    .await;
}

#[cfg(test)]
mod tests {
    use super::*;

    fn message(topic: &str, payload: &str) -> String {
        format!(r#"{{"topic":"{topic}","type":"update","payload":{payload}}}"#)
    }

    #[test]
    fn only_the_wanted_asset_is_read() {
        let btc = message(
            PRICE_TOPIC,
            r#"{"symbol":"btc/usd","value":62001.5,"timestamp":1800000000000}"#,
        );
        let eth = btc.replace("btc/usd", "eth/usd");
        assert!(parse(&btc, "eth").is_empty());
        assert_eq!(
            parse(&eth, "eth"),
            vec![OracleMessage::Price {
                time_ms: 1_800_000_000_000,
                value: 62001.5,
            }]
        );
    }

    #[test]
    fn the_average_topic_gives_averages() {
        let sixty = message(
            AVERAGE_TOPIC,
            r#"{"symbol":"btc/usd","window_s":60,"timestamp":1800000000000,"value":62000.5}"#,
        );
        assert!(matches!(
            parse(&sixty, "btc")[0],
            OracleMessage::Average { value, .. } if value == 62000.5
        ));
        let other = sixty.replace("\"window_s\":60", "\"windowSeconds\":30");
        assert!(parse(&other, "btc").is_empty());
    }

    #[test]
    fn lists_and_histories_are_read() {
        let history = message(
            PRICE_TOPIC,
            r#"{"symbol":"sol/usd","data":[{"timestamp":1000,"value":1.5},{"timestamp":2000,"value":1.6}]}"#,
        );
        assert_eq!(parse(&history, "sol").len(), 2);
        let list = message(
            PRICE_TOPIC,
            r#"[{"symbol":"sol/usd","timestamp":1000,"value":1.5},{"symbol":"btc/usd","timestamp":1000,"value":2}]"#,
        );
        assert_eq!(parse(&list, "sol").len(), 1);
    }

    #[test]
    fn old_prices_keep_their_own_time() {
        assert_eq!(seen_at(99_000, 100_000), 100_000);
        assert_eq!(seen_at(40_000, 100_000), 40_000);
        assert_eq!(seen_at(0, 100_000), 100_000);
    }

    #[test]
    fn there_is_one_subscription_message_per_topic() {
        let messages = subscribe_messages();
        assert_eq!(messages.len(), 2);
        assert!(messages[0].contains(PRICE_TOPIC) && messages[1].contains(AVERAGE_TOPIC));
    }
}

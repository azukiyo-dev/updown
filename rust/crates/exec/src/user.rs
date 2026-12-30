//! Our own orders and trades, as the exchange announces them on its private socket.

use std::time::Duration;

use serde_json::{json, Value};
use updown_core::clock::now_ms;
use updown_core::ws::{self, Feed, Signal};
use updown_core::Action;

use crate::exchange::{Execution, News};
use crate::keys::ApiKeys;

/// A trade where this account took part.
pub(crate) struct Trade {
    pub id: String,
    pub token: String,
    /// What the one who took did.
    pub action: Action,
    pub price: f64,
    pub shares: f64,
    pub time_ms: i64,
    /// It did not go through after all.
    pub failed: bool,
    pub taker_order: String,
    /// The exchange says this account took.
    pub took: bool,
    pub makers: Vec<Maker>,
}

/// One waiting order that a trade met.
pub(crate) struct Maker {
    pub order: String,
    /// The API key of its owner.
    pub owner: String,
    pub token: String,
    pub action: Option<Action>,
    pub price: f64,
    pub shares: f64,
}

/// The parts of a trade that belong to our orders.
pub(crate) fn ours(trade: &Trade, key: &str) -> Vec<Execution> {
    let execution = |order: &str, token: &str, action, price, shares| Execution {
        trade: trade.id.clone(),
        order: order.to_string(),
        token: token.to_string(),
        action,
        price,
        shares,
        time_ms: trade.time_ms,
        failed: trade.failed,
    };
    let mut out: Vec<Execution> = trade
        .makers
        .iter()
        .filter(|m| m.owner.eq_ignore_ascii_case(key))
        .map(|m| {
            // On the same token the maker did the opposite. On the other token, the two
            // orders were in the same direction.
            let action = m.action.unwrap_or(if m.token == trade.token {
                trade.action.other()
            } else {
                trade.action
            });
            execution(&m.order, &m.token, action, m.price, m.shares)
        })
        .collect();
    if trade.took || out.is_empty() {
        out.push(execution(
            &trade.taker_order,
            &trade.token,
            trade.action,
            trade.price,
            trade.shares,
        ));
    }
    out
}

fn text<'a>(value: &'a Value, key: &str) -> &'a str {
    value.get(key).and_then(Value::as_str).unwrap_or("")
}

fn number(value: &Value) -> Option<f64> {
    let n = match value {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => s.parse().ok(),
        _ => None,
    }?;
    n.is_finite().then_some(n)
}

fn action(side: &str) -> Option<Action> {
    match side {
        "BUY" | "buy" => Some(Action::Buy),
        "SELL" | "sell" => Some(Action::Sell),
        _ => None,
    }
}

fn trade(event: &Value) -> Option<Trade> {
    let makers = event["maker_orders"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|m| {
            Some(Maker {
                order: text(m, "order_id").to_string(),
                owner: text(m, "owner").to_string(),
                token: text(m, "asset_id").to_string(),
                action: action(text(m, "side")),
                price: number(&m["price"])?,
                shares: number(&m["matched_amount"])?,
            })
        })
        .collect();
    Some(Trade {
        id: text(event, "id").to_string(),
        token: text(event, "asset_id").to_string(),
        action: action(text(event, "side"))?,
        price: number(&event["price"])?,
        shares: number(&event["size"])?,
        time_ms: now_ms(),
        failed: text(event, "status").eq_ignore_ascii_case("failed"),
        taker_order: text(event, "taker_order_id").to_string(),
        took: text(event, "trader_side").eq_ignore_ascii_case("taker"),
        makers,
    })
}

/// Reads one message of the socket. `key` is our API key.
pub(crate) fn parse(message: &str, key: &str) -> Vec<News> {
    let events = match serde_json::from_str::<Value>(message) {
        Ok(Value::Array(events)) => events,
        Ok(event) => vec![event],
        Err(_) => return Vec::new(),
    };
    let mut news = Vec::new();
    for event in &events {
        match text(event, "event_type") {
            "trade" => {
                if let Some(trade) = trade(event) {
                    news.extend(ours(&trade, key).into_iter().map(News::Execution));
                }
            }
            "order" if text(event, "type").eq_ignore_ascii_case("cancellation") => {
                news.push(News::Gone(text(event, "id").to_string()));
            }
            _ => {}
        }
    }
    news
}

fn subscribe_message(api: &ApiKeys) -> String {
    json!({
        "type": "user",
        "operation": "subscribe",
        "markets": [],
        "assets_ids": [],
        "initial_dump": true,
        "auth": {
            "apiKey": api.key.expose(),
            "secret": api.secret.expose(),
            "passphrase": api.passphrase.expose(),
        },
    })
    .to_string()
}

/// Follows our orders and trades until `on` returns false.
pub async fn run(url: String, api: ApiKeys, mut on: impl FnMut(News) -> bool + Send) {
    let feed = Feed {
        name: "account",
        url,
        subscribe: vec![subscribe_message(&api)],
        ping_text: Some("PING"),
        ping_every: Duration::from_secs(10),
        // This channel can stay quiet for long: the account is also asked regularly.
        silence: Duration::from_secs(3600),
    };
    let key = api.key.clone();
    ws::run(feed, |signal| match signal {
        Signal::Text(message) => parse(message, key.expose()).into_iter().all(&mut on),
        Signal::Lost => on(News::Lost),
    })
    .await;
}

#[cfg(test)]
mod tests {
    use super::*;

    const TRADE: &str = r#"{"event_type":"trade","id":"t1","asset_id":"up","side":"BUY",
        "size":"12","price":"0.40","status":"MATCHED","taker_order_id":"their-order",
        "maker_orders":[
          {"order_id":"mine-down","owner":"me","asset_id":"down","matched_amount":"5","price":"0.60"},
          {"order_id":"mine-up","owner":"ME","asset_id":"up","matched_amount":"3","price":"0.40"},
          {"order_id":"other","owner":"them","asset_id":"up","matched_amount":"4","price":"0.40"}
        ]}"#;

    fn executions(message: &str) -> Vec<Execution> {
        parse(message, "me")
            .into_iter()
            .filter_map(|n| match n {
                News::Execution(e) => Some(e),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn as_maker_only_our_own_orders_count() {
        let found = executions(TRADE);
        let short: Vec<(&str, Action, f64, f64)> = found
            .iter()
            .map(|e| (e.order.as_str(), e.action, e.price, e.shares))
            .collect();
        assert_eq!(
            short,
            [
                // The other token: both bought. The same token: the taker bought, we sold.
                ("mine-down", Action::Buy, 0.60, 5.0),
                ("mine-up", Action::Sell, 0.40, 3.0),
            ]
        );
    }

    #[test]
    fn as_taker_the_whole_trade_counts() {
        let message = r#"[{"event_type":"trade","id":"t2","asset_id":"up","side":"SELL",
            "size":"5","price":"0.30","status":"FAILED","taker_order_id":"mine",
            "trader_side":"TAKER","maker_orders":[]}]"#;
        let found = executions(message);
        assert_eq!(found.len(), 1);
        assert_eq!((found[0].order.as_str(), found[0].shares), ("mine", 5.0));
        assert!(found[0].failed);
    }

    #[test]
    fn a_cancelled_order_is_announced() {
        let message = r#"{"event_type":"order","type":"CANCELLATION","id":"o9"}"#;
        assert_eq!(parse(message, "me"), [News::Gone("o9".into())]);
        assert!(parse("PONG", "me").is_empty());
    }
}

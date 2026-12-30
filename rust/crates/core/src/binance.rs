//! Public Binance market data. Its price moves a few seconds before the oracle.

use std::time::Duration;

use serde_json::Value;

use crate::json::{number, text};
use crate::ws::{self, Feed, Signal};

pub fn pair(asset: &str) -> String {
    format!("{}USDT", asset.to_ascii_uppercase())
}

pub fn book_ticker_url(base: &str, asset: &str) -> String {
    format!("{base}/{asset}usdt@bookTicker")
}

/// The price halfway between the best bid and ask of a `bookTicker` message.
pub fn parse_book_ticker(message: &str, asset: &str) -> Option<f64> {
    let v: Value = serde_json::from_str(message).ok()?;
    let name = text(&v, "s");
    if !name.is_empty() && name != pair(asset) {
        return None;
    }
    let bid = number(&v["b"]).filter(|p| *p > 0.0)?;
    let ask = number(&v["a"]).filter(|p| *p > 0.0)?;
    Some((bid + ask) / 2.0)
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Trade {
    pub id: u64,
    pub time_ms: i64,
    pub price: f64,
    pub quantity: f64,
    /// True when the seller took the order.
    pub buyer_is_maker: bool,
}

/// Reads a `trade` or `aggTrade` message, spot or futures.
pub fn parse_trade(message: &str) -> Option<Trade> {
    let v: Value = serde_json::from_str(message).ok()?;
    let id_key = match text(&v, "e") {
        "trade" => "t",
        "aggTrade" => "a",
        _ => return None,
    };
    // Futures also report liquidations and insurance trades: those are not market trades.
    if v["X"].as_str().is_some_and(|x| x != "MARKET") {
        return None;
    }
    Some(Trade {
        id: v[id_key].as_u64().unwrap_or(0),
        time_ms: number(&v["T"])? as i64,
        price: number(&v["p"]).filter(|p| *p > 0.0)?,
        quantity: number(&v["q"])?,
        buyer_is_maker: v["m"].as_bool().unwrap_or(false),
    })
}

/// Follows the price of one asset until `on` returns false.
pub async fn run(base: String, asset: String, mut on: impl FnMut(f64) -> bool + Send) {
    let feed = Feed {
        name: "binance",
        url: book_ticker_url(&base, &asset),
        subscribe: Vec::new(),
        ping_text: None,
        ping_every: Duration::from_secs(20),
        silence: Duration::from_secs(30),
    };
    ws::run(feed, |signal| match signal {
        Signal::Text(message) => parse_book_ticker(message, &asset).is_none_or(&mut on),
        Signal::Lost => true,
    })
    .await;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_address_follows_the_asset() {
        assert_eq!(
            book_ticker_url("wss://x/ws", "eth"),
            "wss://x/ws/ethusdt@bookTicker"
        );
        assert_eq!(pair("sol"), "SOLUSDT");
    }

    #[test]
    fn the_price_is_between_bid_and_ask() {
        let message = r#"{"u":1,"s":"ETHUSDT","b":"3000.0","B":"1","a":"3001.0","A":"2"}"#;
        assert_eq!(parse_book_ticker(message, "eth"), Some(3000.5));
        assert_eq!(parse_book_ticker(message, "btc"), None);
    }

    #[test]
    fn trades_are_read_with_their_direction() {
        let futures = r#"{"e":"trade","T":1800000000403,"t":7,"p":"62000.5","q":"0.010","X":"MARKET","m":true}"#;
        let trade = parse_trade(futures).unwrap();
        assert_eq!((trade.id, trade.price, trade.quantity), (7, 62000.5, 0.01));
        assert!(trade.buyer_is_maker);
        assert!(parse_trade(&futures.replace("MARKET", "INSURANCE_FUND")).is_none());
        let spot = r#"{"e":"aggTrade","a":9,"T":1800000000403,"p":"2","q":"3","m":false}"#;
        assert_eq!(parse_trade(spot).unwrap().id, 9);
    }
}

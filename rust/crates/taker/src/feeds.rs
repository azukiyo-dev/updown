//! The data only the taker needs: Binance futures and spot trades, and the books with
//! the times of the exchange.

use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use tokio::task::JoinHandle;
use updown_core::binance::{parse_trade, Trade};
use updown_core::clob::{self, ClobMessage};
use updown_core::market::Market;
use updown_core::ws::{self, Feed, Signal};
use updown_exec::feeds::Inputs;
use updown_exec::strategy::Input;

use crate::book;
use crate::strategy::Data;

pub const FUTURES_URL: &str = "wss://fstream.binance.com/ws";
const FUTURES_SOCKETS: usize = 8;
const SPOT_SOCKETS: usize = 3;

/// Several connections to one stream. Each trade is taken from the first to bring it.
fn race(
    name: &'static str,
    url: String,
    sockets: usize,
    inputs: Inputs<Data>,
    data: fn(Trade) -> Data,
) {
    let newest = Arc::new(AtomicU64::new(0));
    for _ in 0..sockets {
        let feed = Feed {
            name,
            url: url.clone(),
            subscribe: Vec::new(),
            ping_text: None,
            ping_every: Duration::from_secs(20),
            silence: Duration::from_secs(60),
        };
        let (newest, inputs) = (newest.clone(), inputs.clone());
        tokio::spawn(ws::run(feed, move |signal| match signal {
            Signal::Text(message) => match parse_trade(message) {
                Some(trade) if first(&newest, trade.id) => {
                    inputs.send(Input::Extra(data(trade))).is_ok()
                }
                _ => true,
            },
            Signal::Lost => true,
        }));
    }
}

fn first(newest: &AtomicU64, id: u64) -> bool {
    newest.fetch_max(id, Ordering::Relaxed) < id
}

pub fn futures(base: &str, inputs: Inputs<Data>) {
    let url = format!("{base}/btcusdt@trade");
    race("futures", url, FUTURES_SOCKETS, inputs, |trade| {
        Data::Futures {
            time_ms: trade.time_ms,
            price: trade.price,
            size: if trade.buyer_is_maker {
                -trade.quantity
            } else {
                trade.quantity
            },
        }
    });
}

pub fn spot(base: &str, inputs: Inputs<Data>) {
    let url = format!("{base}/btcusdt@aggTrade");
    race("spot", url, SPOT_SOCKETS, inputs, |trade| Data::Spot {
        time_ms: trade.time_ms,
        price: trade.price,
    });
}

/// The books of one market, as the engine reads them and as the model does.
pub fn books(url: String, market: &Market, inputs: Inputs<Data>) -> JoinHandle<()> {
    let tokens = [market.up_token.clone(), market.down_token.clone()];
    let feed = Feed {
        name: "book",
        url,
        subscribe: vec![clob::subscribe_message(&tokens)],
        ping_text: Some("PING"),
        ping_every: Duration::from_secs(10),
        silence: Duration::from_secs(45),
    };
    tokio::spawn(ws::run(feed, move |signal| match signal {
        Signal::Text(message) => {
            let shared = clob::parse(message).into_iter().map(Input::Book);
            let timed = book::read(message, [&tokens[0], &tokens[1]])
                .into_iter()
                .map(|event| Input::Extra(Data::Book(event)));
            shared.chain(timed).all(|input| inputs.send(input).is_ok())
        }
        Signal::Lost => inputs.send(Input::Book(ClobMessage::Lost)).is_ok(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_trade_is_taken_once() {
        let newest = AtomicU64::new(0);
        let taken = [5, 5, 6, 4, 7].map(|id| first(&newest, id));
        assert_eq!(taken, [true, false, true, false, true]);
    }
}

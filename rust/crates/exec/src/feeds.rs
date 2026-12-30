//! The public data feeds. No key is used and nothing is sent but subscriptions.

use std::time::Duration;

use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender};
use tokio::task::JoinHandle;
use tokio::time::sleep;
use updown_core::clock::now_ms;
use updown_core::market::{fetch_market, fetch_winner, window_start, Market};
use updown_core::net::HttpClient;
use updown_core::{binance, clob, oracle};

use crate::strategy::Input;

pub type Inputs<E> = UnboundedSender<Input<E>>;

/// The books and public trades of one market.
pub fn book_feed<E: Send + 'static>(
    url: String,
    market: &Market,
    inputs: Inputs<E>,
) -> JoinHandle<()> {
    let tokens = vec![market.up_token.clone(), market.down_token.clone()];
    tokio::spawn(clob::run(url, tokens, move |message| {
        inputs.send(Input::Book(message)).is_ok()
    }))
}

pub fn oracle_feed<E: Send + 'static>(url: String, asset: String, inputs: Inputs<E>) {
    tokio::spawn(oracle::run(url, asset, move |message| {
        inputs.send(Input::Oracle(message)).is_ok()
    }));
}

pub fn binance_feed<E: Send + 'static>(url: String, asset: String, inputs: Inputs<E>) {
    tokio::spawn(binance::run(url, asset, move |price| {
        inputs.send(Input::Binance(price)).is_ok()
    }));
}

/// Announces each new market and follows its books.
pub async fn follow_markets<E: Send + 'static>(
    client: HttpClient,
    gamma: String,
    asset: String,
    minutes: u32,
    inputs: Inputs<E>,
    books: impl Fn(&Market, Inputs<E>) -> JoinHandle<()> + Send,
) {
    let mut following: Option<JoinHandle<()>> = None;
    let mut current = None;
    loop {
        let start = window_start(now_ms() / 1000, minutes);
        if current != Some(start) {
            match fetch_market(&client, &gamma, &asset, minutes, start).await {
                Ok(market) => {
                    if let Some(task) = following.take() {
                        task.abort();
                    }
                    if inputs.send(Input::Market(market.clone())).is_err() {
                        return;
                    }
                    following = Some(books(&market, inputs.clone()));
                    current = Some(start);
                }
                Err(e) => {
                    eprintln!("[market] {e}");
                    sleep(Duration::from_secs(2)).await;
                }
            }
        }
        sleep(Duration::from_millis(200)).await;
    }
}

/// Asks for the result of each market that the engine names.
pub async fn look_up_results<E: Send + 'static>(
    client: HttpClient,
    gamma: String,
    mut lookups: UnboundedReceiver<String>,
    inputs: Inputs<E>,
) {
    while let Some(slug) = lookups.recv().await {
        match fetch_winner(&client, &gamma, &slug).await {
            Ok(Some(side)) => {
                let _ = inputs.send(Input::Winner { slug, side });
            }
            Ok(None) => {}
            Err(e) => eprintln!("[result] {slug}: {e}"),
        }
    }
}

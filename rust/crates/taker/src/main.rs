//! `updown-taker`: a fast bot for the 5 minute Bitcoin Up or Down markets.

use std::time::Duration;

use anyhow::Result;
use clap::Parser;
use updown_exec::feeds::oracle_feed;
use updown_exec::start::{launch, Bot, Options};

mod book;
mod exit;
mod fair;
mod feeds;
mod math;
mod model;
mod rules;
mod signal;
mod strategy;

use exit::Exit;
use model::Model;
use strategy::Taker;

/// No order goes out on a book older than this.
const MAX_BOOK_AGE_MS: i64 = 3_000;
const TICK: Duration = Duration::from_millis(100);

/// Buys after a sharp move of the Binance price in the 5 minute Bitcoin markets.
/// Simulated unless --real is given.
///
/// Stop it with Ctrl+C, or create a file named `stop` in the folder of the run.
#[derive(Debug, Parser)]
#[command(name = "updown-taker", version)]
struct Args {
    /// When bought shares are sold before the market ends
    #[arg(long, value_enum, default_value_t = Exit::Overvalued)]
    exit: Exit,

    #[arg(long, default_value = feeds::FUTURES_URL, hide = true, conflicts_with = "real")]
    futures_url: String,

    #[command(flatten)]
    options: Options,
}

#[tokio::main]
async fn main() -> Result<()> {
    let args = Args::parse();
    let strategy = Taker::new(Model::load()?, args.exit);
    let futures = args.futures_url;
    let bot = Bot {
        name: "taker",
        strategy,
        asset: "btc".into(),
        max_book_age_ms: MAX_BOOK_AGE_MS,
        tick: TICK,
        notes: vec!["winning shares are not redeemed by this program".into()],
        pairs: None,
        feeds: Box::new(move |endpoints, inputs| {
            oracle_feed(endpoints.live_data.clone(), "btc".into(), inputs.clone());
            feeds::futures(&futures, inputs.clone());
            feeds::spot(&endpoints.binance, inputs);
        }),
        books: Box::new(|endpoints, market, inputs| {
            feeds::books(endpoints.clob.clone(), market, inputs)
        }),
    };
    launch(bot, args.options).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_exit_rule_that_does_not_exist_is_an_error() {
        let args = Args::try_parse_from(["updown-taker"]).unwrap();
        assert_eq!(args.exit, Exit::Overvalued);
        assert!(!args.options.real);
        assert!(Args::try_parse_from(["updown-taker", "--exit", "low-chance"]).is_ok());
        assert!(Args::try_parse_from(["updown-taker", "--exit", "overvaluedd"]).is_err());
    }

    #[test]
    fn real_mode_takes_no_other_address() {
        let args = [
            "updown-taker",
            "--real",
            "--futures-url",
            "ws://127.0.0.1:1",
        ];
        assert!(Args::try_parse_from(args).is_err());
    }
}

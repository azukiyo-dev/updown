//! `updown-maker`: a market maker for the 5 minute Up or Down markets.

use std::time::Duration;

use anyhow::{bail, Result};
use clap::Parser;
use updown_core::market::is_asset;
use updown_exec::feeds::{binance_feed, book_feed, oracle_feed};
use updown_exec::start::{launch, Bot, Options};
use updown_exec::strategy::Strategy;

mod presets;
mod quote;
mod strategy;

use presets::{find, Preset, PRESETS, SIZE};
use strategy::Maker;

/// No order goes out on a book silent for longer, and the waiting ones are cancelled.
const MAX_BOOK_AGE_MS: i64 = 20_000;
const TICK: Duration = Duration::from_millis(50);

/// Market maker for the 5 minute Up or Down markets. Simulated unless --real is given.
///
/// Stop it with Ctrl+C, or create a file named `stop` in the folder of the run. Both
/// cancel every order.
#[derive(Debug, Parser)]
#[command(name = "updown-maker", version)]
struct Args {
    /// Asset of the markets, such as btc, eth, sol or xrp
    #[arg(long, default_value = "btc", value_parser = asset)]
    asset: String,

    /// Which strategy to run, see --list
    #[arg(long, default_value = "spread-3")]
    strategy: String,

    /// Shares of one order, 5 at least
    #[arg(long, default_value_t = SIZE, value_parser = shares)]
    size: f64,

    /// Print the strategies and exit
    #[arg(long)]
    list: bool,

    #[command(flatten)]
    options: Options,
}

fn asset(value: &str) -> Result<String, String> {
    let name = value.to_ascii_lowercase();
    is_asset(&name)
        .then_some(name)
        .ok_or_else(|| "use a short name such as btc or eth".into())
}

fn shares(value: &str) -> Result<f64, String> {
    value
        .parse()
        .ok()
        .filter(|s: &f64| s.is_finite() && *s >= SIZE)
        .ok_or_else(|| "use 5 shares or more".into())
}

/// Splitting dollars into pairs needs a transaction that this program does not make.
fn choose(id: &str, real: bool) -> Result<Preset> {
    let Some(preset) = find(id) else {
        bail!("no strategy named {id}, see --list");
    };
    if real && preset.split > 0.0 {
        bail!("{id} splits dollars into pairs, which is only simulated: run it on paper");
    }
    Ok(preset)
}

fn notes(preset: &Preset) -> Vec<String> {
    let mut notes = vec!["winning shares are not redeemed by this program".to_string()];
    if preset.merge {
        notes.push("pairs are not merged with real money".into());
    }
    notes
}

#[tokio::main]
async fn main() -> Result<()> {
    let args = Args::parse();
    if args.list {
        for preset in PRESETS {
            println!("{:<20} {}", preset.id, preset.about);
        }
        return Ok(());
    }
    let preset = choose(&args.strategy, args.options.real)?;
    let strategy = Maker::new(preset, args.size, !args.options.real);
    println!("{}: {}", preset.id, strategy.about().about);
    let asset = args.asset.clone();
    let bot = Bot {
        name: "maker",
        strategy,
        asset: args.asset,
        max_book_age_ms: MAX_BOOK_AGE_MS,
        tick: TICK,
        notes: notes(&preset),
        feeds: Box::new(move |endpoints, inputs| {
            oracle_feed(endpoints.live_data.clone(), asset.clone(), inputs.clone());
            if preset.binance_lead_bps > 0.0 {
                binance_feed(endpoints.binance.clone(), asset, inputs);
            }
        }),
        books: Box::new(|endpoints, market, inputs| {
            book_feed(endpoints.clob.clone(), market, inputs)
        }),
    };
    launch(bot, args.options).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_command_line_is_paper_with_the_default_strategy() {
        let args = Args::try_parse_from(["updown-maker"]).unwrap();
        assert_eq!(
            (args.asset.as_str(), args.strategy.as_str()),
            ("btc", "spread-3")
        );
        assert_eq!(args.size, 5.0);
        assert!(!args.options.real);
        assert!(Args::try_parse_from(["updown-maker", "--size", "4"]).is_err());
    }

    #[test]
    fn real_mode_refuses_to_split() {
        assert!(choose("mix", true).is_err());
        assert!(choose("mix", false).is_ok());
        assert!(choose("duo", true).is_ok());
        assert!(choose("nothing", false).is_err());
    }
}

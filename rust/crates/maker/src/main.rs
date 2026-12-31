//! `updown-maker`: a market maker for the 5 minute Up or Down markets.

use std::path::PathBuf;
use std::time::Duration;

use anyhow::{bail, Result};
use clap::Parser;
use updown_core::market::is_asset;
use updown_exec::feeds::{binance_feed, book_feed, oracle_feed};
use updown_exec::pairs::Splitting;
use updown_exec::start::{launch, Bot, Options};
use updown_exec::strategy::Strategy;

mod presets;
mod quote;
mod strategy;
mod tape;
mod updown;

use presets::{find, Preset, PRESETS, SIZE};
use strategy::Maker;
use tape::Tape;
use updown::{Updown, RELAYER_ADDRESS, RELAYER_KEY};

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

    /// Also write what the public feeds send to this file, to replay it in the simulator
    #[arg(long, value_name = "FILE")]
    tape: Option<PathBuf>,

    /// The `updown` command of the Python package, which splits and merges with real money
    #[arg(long, value_name = "PROGRAM", default_value = "updown")]
    updown: PathBuf,

    /// The folder that command keeps its files in
    #[arg(long, value_name = "FOLDER", default_value = "data")]
    data: PathBuf,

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

fn choose(id: &str) -> Result<Preset> {
    let Some(preset) = find(id) else {
        bail!("no strategy named {id}, see --list");
    };
    Ok(preset)
}

/// Splitting is part of a strategy, so it needs the relayer keys. Merging only gives the
/// dollars back sooner, so without these keys the pairs are kept.
fn needs_permit(preset: &Preset, has_keys: bool) -> bool {
    preset.split > 0.0 || (preset.merge && has_keys)
}

/// What to know before the start with real money. `permit` says that a permit will be asked.
fn notes(preset: &Preset, permit: bool) -> Vec<String> {
    let mut notes = vec!["winning shares are not redeemed by this program".to_string()];
    if preset.split > 0.0 {
        notes.push(format!(
            "{} dollars are split into pairs when a market opens, by the updown command, \
             which asks you once more to allow it",
            preset.split
        ));
    } else if preset.merge && permit {
        notes.push(
            "pairs are merged back into dollars by the updown command, which asks you once \
             more to allow it"
                .into(),
        );
    } else if preset.merge {
        notes.push(format!(
            "pairs are kept: set {RELAYER_KEY} and {RELAYER_ADDRESS} to merge them"
        ));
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
    let preset = choose(&args.strategy)?;
    // On paper the engine splits and merges by itself and no command is run.
    let updown = Updown::new(args.updown, args.data, |name| std::env::var(name).ok());
    let permit = args.options.real && needs_permit(&preset, updown.has_keys());
    let pairs = permit.then(|| Box::new(updown) as Box<dyn Splitting>);
    let strategy = Maker::new(preset, args.size, permit || !args.options.real);
    println!("{}: {}", preset.id, strategy.about().about);
    let asset = args.asset.clone();
    let tape = Tape::create(args.tape.as_deref())?;
    let books_tape = tape.clone();
    let bot = Bot {
        name: "maker",
        strategy,
        asset: args.asset,
        max_book_age_ms: MAX_BOOK_AGE_MS,
        tick: TICK,
        notes: notes(&preset, permit),
        pairs,
        feeds: Box::new(move |endpoints, inputs| {
            let inputs = tape.relay(inputs);
            oracle_feed(endpoints.live_data.clone(), asset.clone(), inputs.clone());
            if preset.binance_lead_bps > 0.0 {
                binance_feed(endpoints.binance.clone(), asset, inputs);
            } else if tape.is_on() {
                // For the strategies of the replay that follow Binance, not for this bot.
                binance_feed(endpoints.binance.clone(), asset, tape.only::<()>());
            }
        }),
        books: Box::new(move |endpoints, market, inputs| {
            books_tape.market(market);
            book_feed(endpoints.clob.clone(), market, books_tape.relay(inputs))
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
        assert_eq!(args.tape, None);
        assert!(Args::try_parse_from(["updown-maker", "--size", "4"]).is_err());
    }

    #[test]
    fn the_updown_command_and_its_folder_can_be_changed() {
        let args = Args::try_parse_from(["updown-maker"]).unwrap();
        assert_eq!((args.updown, args.data), ("updown".into(), "data".into()));
        let args = Args::try_parse_from(["updown-maker", "--updown", "u", "--data", "d"]);
        let args = args.unwrap();
        assert_eq!((args.updown, args.data), ("u".into(), "d".into()));
    }

    #[test]
    fn a_strategy_is_chosen_by_its_id() {
        assert!(choose("mix").is_ok());
        assert!(choose("nothing").is_err());
    }

    #[test]
    fn pairs_are_merged_with_real_money_when_the_relayer_keys_are_set() {
        let told = |id: &str, has_keys| {
            let preset = find(id).unwrap();
            let permit = needs_permit(&preset, has_keys);
            (permit, notes(&preset, permit).join(" "))
        };
        for id in ["harvest", "harvest-avellaneda", "duo"] {
            let (permit, said) = told(id, true);
            assert!(permit && said.contains("merged back"), "{said}");
            let (permit, said) = told(id, false);
            assert!(!permit && said.contains("pairs are kept"), "{said}");
        }
        // Without the keys, a preset that splits asks for them and does not start.
        let (permit, said) = told("mix", false);
        assert!(permit && said.contains("20 dollars are split"), "{said}");
        assert!(!told("skew", true).0);
    }
}

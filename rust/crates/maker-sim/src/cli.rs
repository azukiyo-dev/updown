use std::path::PathBuf;

use clap::{Parser, Subcommand, ValueEnum};
use updown_core::market::is_asset;
use updown_core::net::Endpoints;
use updown_core::rules::MARKET_MINUTES;

use crate::sim::{Model, CANCEL_MS, LIVE_MS, NEW_LEVEL_QUEUE, SEND_MS};

/// Tries market making strategies on live Up or Down markets. No order is sent.
///
/// Stop it with Ctrl+C, or create a file named `stop` in the folder of the run.
#[derive(Debug, Parser)]
#[command(
    name = "updown-maker-sim",
    version,
    args_conflicts_with_subcommands = true
)]
pub struct Args {
    #[command(subcommand)]
    pub command: Option<Command>,

    /// Asset of the markets, such as btc, eth, sol or xrp
    #[arg(long, default_value = "btc", value_parser = asset)]
    pub asset: String,

    /// Length of the markets in minutes: 5 or 15
    #[arg(long, default_value = "5", value_parser = minutes)]
    pub minutes: u32,

    /// Strategies, families or `all`, separated by commas [default: standard, see --list]
    #[arg(long, value_delimiter = ',')]
    pub strategies: Vec<String>,

    /// Folder where each run writes its files
    #[arg(long, default_value = "data/runs")]
    pub runs_dir: PathBuf,

    /// Money each strategy starts with, in dollars
    #[arg(long, default_value_t = 300.0, value_parser = cash)]
    pub cash: f64,

    /// Also write an event for each order and cancellation (much larger files)
    #[arg(long)]
    pub log_orders: bool,

    /// Print the strategies by family and exit
    #[arg(long)]
    pub list: bool,

    /// Also write what the feeds send to this file, to replay it later
    #[arg(long, value_name = "FILE")]
    pub tape: Option<PathBuf>,

    // For trying the program against a local server.
    #[arg(long, hide = true)]
    pub gamma_url: Option<String>,
    #[arg(long, hide = true)]
    pub clob_url: Option<String>,
    #[arg(long, hide = true)]
    pub live_data_url: Option<String>,
    #[arg(long, hide = true)]
    pub binance_url: Option<String>,
}

#[derive(Debug, Subcommand)]
pub enum Command {
    /// Rank the strategies of a run, family by family
    Stats(StatsArgs),
    /// Play a tape again through the simulator
    Replay(ReplayArgs),
}

#[derive(Debug, clap::Args)]
pub struct StatsArgs {
    /// Folder of the run [default: the newest one]
    pub folder: Option<PathBuf>,

    /// Folder where the runs are
    #[arg(long, default_value = "data/runs")]
    pub runs_dir: PathBuf,
}

#[derive(Debug, clap::Args)]
pub struct ReplayArgs {
    /// Tape written with --tape
    pub tape: PathBuf,

    /// Events file of a real run: place its orders and compare the fills with its fills
    #[arg(long, value_name = "EVENTS")]
    pub journal: Option<PathBuf>,

    /// Strategies, families or `all`, separated by commas [default: standard]
    #[arg(long, value_delimiter = ',', conflicts_with = "journal")]
    pub strategies: Vec<String>,

    /// Money each strategy starts with, in dollars
    #[arg(long, default_value_t = 300.0, value_parser = cash)]
    pub cash: f64,

    /// Also write an event for each order and cancellation
    #[arg(long)]
    pub log_orders: bool,

    /// Folder where the replay writes its files
    #[arg(long, default_value = "data/replays")]
    pub runs_dir: PathBuf,

    /// Who took in each trade: as recorded, or worked out from the best ask
    #[arg(long, value_enum, default_value = "recorded")]
    pub taker_side: TakerSide,

    /// When each trade happened: the time of the exchange, or when it arrived
    #[arg(long, value_enum, default_value = "exchange")]
    pub trade_time: TradeTime,

    /// Multiplies the shares shown in front of an order
    #[arg(long, default_value_t = 1.0, value_parser = not_negative)]
    pub queue_factor: f64,

    /// Shares assumed in front of an order at a price where nobody waited
    #[arg(long, default_value_t = NEW_LEVEL_QUEUE, value_parser = not_negative)]
    pub new_queue: f64,

    /// Milliseconds for an order or a cancellation to reach the exchange
    #[arg(long, default_value_t = SEND_MS, value_parser = milliseconds)]
    pub send_ms: i64,

    /// Milliseconds before an order that arrived can be filled
    #[arg(long, default_value_t = LIVE_MS, value_parser = milliseconds)]
    pub live_ms: i64,

    /// Milliseconds for a cancellation that arrived to take effect
    #[arg(long, default_value_t = CANCEL_MS, value_parser = milliseconds)]
    pub cancel_ms: i64,

    /// Only fill an order when a trade goes through its price
    #[arg(long)]
    pub no_queue_fills: bool,

    /// Keep the orders that would trade at once on arrival
    #[arg(long)]
    pub no_refusal: bool,

    /// Read the orders and cancellations of the journal this many milliseconds later
    #[arg(long, default_value_t = 0, requires = "journal")]
    pub shift_ms: i64,

    /// Extra milliseconds for the cancellations of the journal
    #[arg(long, default_value_t = 0, requires = "journal")]
    pub cancel_shift_ms: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, ValueEnum)]
pub enum TakerSide {
    Recorded,
    Book,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, ValueEnum)]
pub enum TradeTime {
    Exchange,
    Arrival,
}

impl ReplayArgs {
    pub fn model(&self) -> Model {
        Model {
            send_ms: self.send_ms,
            live_ms: self.live_ms,
            cancel_ms: self.cancel_ms,
            new_level_queue: self.new_queue,
            queue_factor: self.queue_factor,
            fills_at_price: !self.no_queue_fills,
        }
    }
}

impl Args {
    pub fn endpoints(&self) -> Endpoints {
        let default = Endpoints::default();
        Endpoints {
            gamma: self.gamma_url.clone().unwrap_or(default.gamma),
            clob: self.clob_url.clone().unwrap_or(default.clob),
            live_data: self.live_data_url.clone().unwrap_or(default.live_data),
            binance: self.binance_url.clone().unwrap_or(default.binance),
        }
    }
}

fn asset(value: &str) -> Result<String, String> {
    let name = value.to_ascii_lowercase();
    is_asset(&name)
        .then_some(name)
        .ok_or_else(|| "use a short name such as btc or eth".into())
}

fn minutes(value: &str) -> Result<u32, String> {
    value
        .parse()
        .ok()
        .filter(|m| MARKET_MINUTES.contains(m))
        .ok_or_else(|| "use 5 or 15".into())
}

fn not_negative(value: &str) -> Result<f64, String> {
    value
        .parse()
        .ok()
        .filter(|v: &f64| v.is_finite() && *v >= 0.0)
        .ok_or_else(|| "use 0 or more".into())
}

fn milliseconds(value: &str) -> Result<i64, String> {
    value
        .parse()
        .ok()
        .filter(|v: &i64| (0..=60_000).contains(v))
        .ok_or_else(|| "use 0 to 60000 milliseconds".into())
}

fn cash(value: &str) -> Result<f64, String> {
    value
        .parse()
        .ok()
        .filter(|c: &f64| c.is_finite() && *c > 0.0)
        .ok_or_else(|| "use a positive number of dollars".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_defaults_are_bitcoin_five_minutes_and_all_strategies() {
        let args = Args::try_parse_from(["updown-maker-sim"]).unwrap();
        assert_eq!((args.asset.as_str(), args.minutes), ("btc", 5));
        assert_eq!(args.cash, 300.0);
        assert!(args.strategies.is_empty());
        assert_eq!(args.endpoints().gamma, Endpoints::default().gamma);
    }

    #[test]
    fn the_commands_read_their_own_flags() {
        let args = Args::try_parse_from(["updown-maker-sim", "--tape", "t.jsonl"]).unwrap();
        assert!(args.command.is_none() && args.tape.is_some());
        let args = Args::try_parse_from(["updown-maker-sim", "stats"]).unwrap();
        assert!(matches!(
            args.command,
            Some(Command::Stats(StatsArgs { folder: None, .. }))
        ));
        let line = [
            "updown-maker-sim",
            "replay",
            "t.jsonl",
            "--queue-factor",
            "2",
        ];
        let Some(Command::Replay(replay)) = Args::try_parse_from(line).unwrap().command else {
            panic!("not a replay");
        };
        assert_eq!(replay.model().queue_factor, 2.0);
        assert_eq!(replay.model().send_ms, SEND_MS);
        for bad in [
            &["replay", "t", "--new-queue", "-1"][..],
            &["replay", "t", "--shift-ms", "5"],
            &["replay", "t", "--journal", "e", "--strategies", "all"],
            &["--asset", "eth", "replay", "t"],
        ] {
            let line = ["updown-maker-sim"].iter().chain(bad);
            assert!(Args::try_parse_from(line).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn flags_are_read_and_checked() {
        let args = Args::try_parse_from([
            "updown-maker-sim",
            "--asset",
            "ETH",
            "--minutes",
            "15",
            "--strategies",
            "ladder,two-sided",
        ])
        .unwrap();
        assert_eq!((args.asset.as_str(), args.minutes), ("eth", 15));
        assert_eq!(args.strategies, ["ladder", "two-sided"]);
        for bad in [["--minutes", "10"], ["--cash", "-1"], ["--asset", "a/b"]] {
            assert!(Args::try_parse_from(["updown-maker-sim", bad[0], bad[1]]).is_err());
        }
    }
}

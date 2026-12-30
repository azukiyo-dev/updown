use std::path::PathBuf;

use clap::Parser;
use updown_core::market::is_asset;
use updown_core::net::Endpoints;
use updown_core::rules::MARKET_MINUTES;

/// Tries market making strategies on live Up or Down markets. No order is sent.
///
/// Stop it with Ctrl+C, or create a file named `stop` in the folder of the run.
#[derive(Debug, Parser)]
#[command(name = "updown-maker-sim", version)]
pub struct Args {
    /// Asset of the markets, such as btc, eth, sol or xrp
    #[arg(long, default_value = "btc", value_parser = asset)]
    pub asset: String,

    /// Length of the markets in minutes: 5 or 15
    #[arg(long, default_value = "5", value_parser = minutes)]
    pub minutes: u32,

    /// Strategies to run, separated by commas [default: all, see --list]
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

    /// Print the strategies and exit
    #[arg(long)]
    pub list: bool,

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

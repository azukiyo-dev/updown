//! What a strategy is, and the list of them. Each one lives in its own file.

mod avellaneda;
mod common;
mod fair_quotes;
mod follow_binance;
mod ladder;
mod late_favorite;
mod learned_zones;
mod micro_price;
mod pair_with_asks;
mod sell_inventory;
mod split_and_quote;
mod split_pairs;
mod taker_exit;
mod two_sided;
mod view;

#[cfg(test)]
mod tests;

pub use view::View;

use serde_json::Value;
use updown_core::runfiles::StrategyKind;
use updown_core::{Action, Side};

use crate::sim::Bought;

#[derive(Clone, Copy, Debug)]
pub struct About {
    /// Short id, used on the command line and in the files.
    pub id: &'static str,
    pub name: &'static str,
    /// One sentence that explains it.
    pub text: &'static str,
    pub kind: StrategyKind,
}

/// How the engine runs a strategy.
#[derive(Clone, Copy, Debug)]
pub struct Config {
    /// Quotes again after this long.
    pub every_ms: i64,
    /// Also quotes again as soon as the book changes.
    pub on_book_change: bool,
    /// Cancels everything and stops quoting in the last seconds of a market.
    pub stop_seconds: i64,
    /// Pairs of shares bought at a dollar each when a market opens.
    pub split_pairs: f64,
    /// Cancels the orders on the losing side as soon as the oracle price moves.
    pub cancel_on_oracle_move: bool,
    /// Cancels the orders on the losing side when Binance moves this much in 2 seconds, in
    /// basis points. 0 means never.
    pub cancel_on_binance_bps: f64,
}

impl Default for Config {
    fn default() -> Self {
        Config {
            every_ms: 1000,
            on_book_change: true,
            stop_seconds: 12,
            split_pairs: 0.0,
            cancel_on_oracle_move: false,
            cancel_on_binance_bps: 0.0,
        }
    }
}

/// An order the strategy wants to have waiting.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Quote {
    pub side: Side,
    pub action: Action,
    pub cents: i64,
    pub shares: f64,
}

pub trait Strategy: Send {
    fn about(&self) -> About;

    fn config(&self) -> Config {
        Config::default()
    }

    /// Its own settings, shown on the web page.
    fn settings(&self) -> Vec<(&'static str, Value)>;

    /// All the orders it wants waiting now. An order that is not listed is cancelled.
    fn quotes(&self, view: &View) -> Vec<Quote>;

    /// Shares to sell at once, at the price of the buyers. Asked once per side and market
    /// until it answers.
    fn take(&self, _view: &View) -> Option<(Side, f64)> {
        None
    }

    /// Called when the official result of a market is known.
    fn learn(&mut self, _bought: &[Bought], _winner: Side) {}
}

pub fn all() -> Vec<Box<dyn Strategy>> {
    vec![
        Box::new(two_sided::TwoSided),
        Box::new(avellaneda::Avellaneda),
        Box::new(micro_price::MicroPrice),
        Box::new(pair_with_asks::PairWithAsks),
        Box::new(split_and_quote::SplitAndQuote),
        Box::new(fair_quotes::FairQuotes),
        Box::new(follow_binance::FollowBinance),
        Box::new(late_favorite::LateFavorite),
        Box::new(sell_inventory::SellInventory),
        Box::new(ladder::Ladder),
        Box::new(split_pairs::SplitPairs),
        Box::new(taker_exit::TakerExit),
        Box::new(learned_zones::LearnedZones::default()),
    ]
}

/// The strategies with these ids, or all of them when the list is empty.
pub fn select(ids: &[String]) -> Result<Vec<Box<dyn Strategy>>, String> {
    let mut available = all();
    if ids.is_empty() {
        return Ok(available);
    }
    let mut chosen = Vec::new();
    for id in ids {
        match available.iter().position(|s| s.about().id == id) {
            Some(i) => chosen.push(available.remove(i)),
            None => {
                let known: Vec<_> = all().iter().map(|s| s.about().id).collect();
                return Err(format!(
                    "unknown or repeated strategy `{id}`, choose from: {}",
                    known.join(", ")
                ));
            }
        }
    }
    Ok(chosen)
}

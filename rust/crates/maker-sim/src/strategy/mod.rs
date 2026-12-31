//! What a strategy is, and the list of them. Each one lives in its own file.

mod avellaneda;
mod catalog;
mod common;
mod fair_quotes;
mod follow_binance;
mod ladder;
mod late_favorite;
mod learned_zones;
mod micro_price;
mod pair_with_asks;
pub mod presets;
mod sell_inventory;
mod signals;
mod split_and_quote;
mod split_pairs;
mod taker_exit;
mod two_sided;
pub mod variant;
mod view;
mod zones;

#[cfg(test)]
mod tests;

pub use catalog::{families, select};
pub use signals::Signals;
pub use view::{weighted_middle, View};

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
    /// Also quotes again when the weighted middle price of Up moves by a cent.
    pub on_price_move: bool,
    /// How far back a Binance move is measured.
    pub binance_window_ms: i64,
    /// How long a side stays without orders after a Binance move.
    pub binance_block_ms: i64,
    /// A Binance move cancels the winning side, the one at risk for asks.
    pub binance_cancels_winning_side: bool,
    /// An order this many cents from the wanted price at most keeps its place.
    pub keep_within_cents: i64,
    /// A change of price must be wanted this long before it is made.
    pub change_after_ms: i64,
    /// Needs to know how far the price moved after its trades.
    pub marks_toxicity: bool,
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
            on_price_move: false,
            binance_window_ms: 2000,
            binance_block_ms: 1500,
            binance_cancels_winning_side: false,
            keep_within_cents: 0,
            change_after_ms: 0,
            marks_toxicity: false,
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

    /// `quotes` with what the simulator knows beyond the books.
    fn quotes_with(&self, view: &View, _signals: &Signals) -> Vec<Quote> {
        self.quotes(view)
    }

    /// `take` with what the simulator knows beyond the books.
    fn take_with(&self, view: &View, _signals: &Signals) -> Option<(Side, f64)> {
        self.take(view)
    }

    /// Called when the official result of a market is known.
    fn learn(&mut self, _bought: &[Bought], _winner: Side) {}
}

/// The standard strategies, run when none is chosen.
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

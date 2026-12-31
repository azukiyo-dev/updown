//! A strategy made of rules. Every preset is one set of them.

mod bids;
mod exits;
mod inventory;
mod model;
mod pairs;
mod rules;
mod sales;
mod settings;

#[cfg(test)]
mod tests;

pub use rules::{
    Anchor, BelowFloor, Exposure, Lean, Learning, PairFloor, Reference, Rules, SellAs, SellSides,
    SizeRule, Skew, Style,
};

use serde_json::Value;
use updown_core::runfiles::StrategyKind;
use updown_core::Side;

use super::zones::{learn, Zone, ZONES};
use super::{About, Config, Quote, Signals, Strategy, View};
use crate::sim::Bought;

pub struct Variant {
    about: About,
    rules: Rules,
    zones: [Zone; ZONES],
}

impl Variant {
    pub fn new(id: &'static str, name: &'static str, text: &'static str, rules: Rules) -> Variant {
        let kind = match rules.style {
            Style::Favorite | Style::Outsider => StrategyKind::Price,
            Style::TwoSided | Style::Inventory | Style::PairSeller => StrategyKind::Making,
        };
        Variant {
            about: About {
                id,
                name,
                text,
                kind,
            },
            rules,
            zones: [Zone::default(); ZONES],
        }
    }

    pub fn id(&self) -> &'static str {
        self.about.id
    }

    pub fn rules(&self) -> &Rules {
        &self.rules
    }
}

impl Strategy for Variant {
    fn about(&self) -> About {
        self.about
    }

    fn config(&self) -> Config {
        let rules = &self.rules;
        Config {
            every_ms: rules.every_ms,
            on_book_change: rules.on_book_change,
            stop_seconds: rules.stop_seconds,
            split_pairs: rules.split_pairs,
            cancel_on_oracle_move: rules.cancel_on_oracle_move,
            cancel_on_binance_bps: rules.binance_cancel_bps,
            on_price_move: rules.on_price_move,
            binance_window_ms: rules.binance_window_seconds * 1000,
            binance_block_ms: rules.binance_block_ms,
            // For asks the side at risk is the winning one.
            binance_cancels_winning_side: rules.binance_cancel_reversed
                != (rules.style == Style::PairSeller),
            keep_within_cents: rules.keep_within_cents,
            change_after_ms: rules.change_after_ms,
            marks_toxicity: rules.toxicity_weight > 0.0,
        }
    }

    fn settings(&self) -> Vec<(&'static str, Value)> {
        settings::list(&self.rules)
    }

    fn quotes(&self, view: &View) -> Vec<Quote> {
        self.quotes_with(view, &Signals::default())
    }

    fn quotes_with(&self, view: &View, signals: &Signals) -> Vec<Quote> {
        let rules = &self.rules;
        if rules
            .start_seconds
            .is_some_and(|start| view.seconds_left > start)
        {
            return Vec::new();
        }
        match rules.style {
            Style::Inventory => inventory::quotes(rules, view, signals),
            Style::PairSeller => pairs::quotes(rules, view, signals),
            Style::TwoSided | Style::Favorite | Style::Outsider => {
                let mut quotes = bids::quotes(rules, &self.zones, view, signals);
                if rules.sells {
                    quotes.extend(sales::quotes(rules, view, signals));
                }
                quotes
            }
        }
    }

    fn take(&self, view: &View) -> Option<(Side, f64)> {
        self.take_with(view, &Signals::default())
    }

    fn take_with(&self, view: &View, signals: &Signals) -> Option<(Side, f64)> {
        exits::take(&self.rules, view, signals)
    }

    fn learn(&mut self, bought: &[Bought], winner: Side) {
        if self.rules.learning.is_some() {
            learn(&mut self.zones, bought, winner);
        }
    }
}

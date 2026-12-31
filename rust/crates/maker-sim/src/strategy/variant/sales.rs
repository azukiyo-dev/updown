//! The asks of a variant that also sells what it holds.

use updown_core::Side;

use super::{model, Rules};
use crate::strategy::{common, Quote, Signals, View};

pub fn quotes(rules: &Rules, view: &View, signals: &Signals) -> Vec<Quote> {
    let mut quotes = common::asks(view, |side: Side, _, _| {
        Some(if rules.sells_at_model {
            model::cents(rules, view, signals, side).unwrap_or(50) + rules.sale_margin
        } else {
            view.average_cents(side) + rules.sale_margin
        })
    });
    for quote in &mut quotes {
        quote.shares = rules.order_shares.min(view.held(quote.side).floor());
    }
    quotes
}

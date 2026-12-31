//! Five ways to price, each with different times to quote again.

use super::{preset, Preset};
use crate::strategy::variant::{Anchor, Rules, Style};

fn base(r: &mut Rules) {
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "book-events",
        "Book events",
        "Bids at both best bids, quoting again at every book change.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "book-oracle",
        "Book oracle",
        "Bids at both best bids, cancelling the losing side when the oracle moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "book-moves",
        "Book moves",
        "Bids at both best bids, quoting again when the weighted middle price moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_price_move = true;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "book-100ms",
        "Book 100ms",
        "Bids at both best bids, on a 100 millisecond clock.",
        |r| {
            base(r);
            r.every_ms = 100;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "book-250ms",
        "Book 250ms",
        "Bids at both best bids, on a 250 millisecond clock.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "inventory-events",
        "Inventory events",
        "Bids around a price that leans away from the side already held, quoting again at every book change.",
        |r| {
            base(r);
            r.style = Style::Inventory;
            r.every_ms = 1000;
            r.on_book_change = true;
            r.max_excess = Some(10.0);
        },
    ),
    preset(
        "inventory-oracle",
        "Inventory oracle",
        "Bids around a price that leans away from the side already held, cancelling the losing side when the oracle moves.",
        |r| {
            base(r);
            r.style = Style::Inventory;
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.max_excess = Some(10.0);
        },
    ),
    preset(
        "inventory-moves",
        "Inventory moves",
        "Bids around a price that leans away from the side already held, quoting again when the weighted middle price moves.",
        |r| {
            base(r);
            r.style = Style::Inventory;
            r.every_ms = 1000;
            r.on_price_move = true;
            r.max_excess = Some(10.0);
        },
    ),
    preset(
        "inventory-250ms",
        "Inventory 250ms",
        "Bids around a price that leans away from the side already held, on a 250 millisecond clock.",
        |r| {
            base(r);
            r.style = Style::Inventory;
            r.max_excess = Some(10.0);
        },
    ),
    preset(
        "weighted-events",
        "Weighted events",
        "Bids one cent under the middle price weighted by size, quoting again at every book change.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::WeightedMiddle;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "weighted-oracle",
        "Weighted oracle",
        "Bids one cent under the middle price weighted by size, cancelling the losing side when the oracle moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.anchor = Anchor::WeightedMiddle;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "weighted-moves",
        "Weighted moves",
        "Bids one cent under the middle price weighted by size, quoting again when the weighted middle price moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_price_move = true;
            r.anchor = Anchor::WeightedMiddle;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "weighted-100ms",
        "Weighted 100ms",
        "Bids one cent under the middle price weighted by size, on a 100 millisecond clock.",
        |r| {
            base(r);
            r.every_ms = 100;
            r.anchor = Anchor::WeightedMiddle;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "weighted-250ms",
        "Weighted 250ms",
        "Bids one cent under the middle price weighted by size, on a 250 millisecond clock.",
        |r| {
            base(r);
            r.anchor = Anchor::WeightedMiddle;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "asks-events",
        "Asks events",
        "Bids at both best bids and offers what it holds two cents over its cost, quoting again at every book change.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "asks-oracle",
        "Asks oracle",
        "Bids at both best bids and offers what it holds two cents over its cost, cancelling the losing side when the oracle moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "split-asks-events",
        "Split asks events",
        "Splits dollars into 10 pairs, bids at both best bids and offers what it holds, quoting again at every book change.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.split_pairs = 10.0;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "inventory-100ms",
        "Inventory 100ms",
        "Bids around a price that leans away from the side already held, on a 100 millisecond clock.",
        |r| {
            base(r);
            r.style = Style::Inventory;
            r.every_ms = 100;
            r.max_excess = Some(10.0);
        },
    ),
    preset(
        "asks-moves",
        "Asks moves",
        "Bids at both best bids and offers what it holds two cents over its cost, quoting again when the weighted middle price moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_price_move = true;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "asks-100ms",
        "Asks 100ms",
        "Bids at both best bids and offers what it holds two cents over its cost, on a 100 millisecond clock.",
        |r| {
            base(r);
            r.every_ms = 100;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "asks-250ms",
        "Asks 250ms",
        "Bids at both best bids and offers what it holds two cents over its cost, on a 250 millisecond clock.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "split-asks-oracle",
        "Split asks oracle",
        "Splits dollars into 10 pairs, bids at both best bids and offers what it holds, cancelling the losing side when the oracle moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.split_pairs = 10.0;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "split-asks-moves",
        "Split asks moves",
        "Splits dollars into 10 pairs, bids at both best bids and offers what it holds, quoting again when the weighted middle price moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_price_move = true;
            r.split_pairs = 10.0;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "split-asks-100ms",
        "Split asks 100ms",
        "Splits dollars into 10 pairs, bids at both best bids and offers what it holds, on a 100 millisecond clock.",
        |r| {
            base(r);
            r.every_ms = 100;
            r.split_pairs = 10.0;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
    preset(
        "split-asks-250ms",
        "Split asks 250ms",
        "Splits dollars into 10 pairs, bids at both best bids and offers what it holds, on a 250 millisecond clock.",
        |r| {
            base(r);
            r.split_pairs = 10.0;
            r.max_excess = Some(15.0);
            r.sells = true;
        },
    ),
];

//! How far from the best bid, and how often.

use super::{preset, Preset};
use crate::strategy::variant::Rules;

fn base(r: &mut Rules) {
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "one-cent-under",
        "One cent under",
        "Bids one cent under the best bid on both sides.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.offset_cents = -1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "two-cents-under",
        "Two cents under",
        "Bids two cents under the best bid on both sides.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.offset_cents = -2;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "one-cent-over",
        "One cent over",
        "Bids one cent over the best bid when the spread allows it.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.offset_cents = 1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "every-3s",
        "Every 3s",
        "Two-sided quotes changed every 3 seconds at most.",
        |r| {
            base(r);
            r.every_ms = 3000;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "every-5s",
        "Every 5s",
        "Two-sided quotes changed every 5 seconds at most.",
        |r| {
            base(r);
            r.every_ms = 5000;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "one-cent-under-every-3s",
        "One cent under every 3s",
        "Bids one cent under the best bid and moves every 3 seconds.",
        |r| {
            base(r);
            r.every_ms = 3000;
            r.offset_cents = -1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "oracle-one-cent-under",
        "Oracle one cent under",
        "Bids one cent under the best bid and cancels the losing side when the oracle moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.offset_cents = -1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "two-cents-under-every-30s",
        "Two cents under every 30s",
        "Bids two cents under the best bid and moves every 30 seconds.",
        |r| {
            base(r);
            r.every_ms = 30000;
            r.offset_cents = -2;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "three-cents-under-every-30s",
        "Three cents under every 30s",
        "Bids three cents under the best bid and moves every 30 seconds.",
        |r| {
            base(r);
            r.every_ms = 30000;
            r.offset_cents = -3;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "step-ahead-oracle",
        "Step ahead oracle",
        "Bids one cent over the best bid in wide books and cancels the losing side on oracle moves.",
        |r| {
            base(r);
            r.cancel_on_oracle_move = true;
            r.offset_cents = 1;
            r.min_spread = 3;
        },
    ),
    preset(
        "keep-place-1c",
        "Keep place 1c",
        "Keeps its place in the queue while its price is only one cent off.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.cancel_on_oracle_move = true;
            r.keep_within_cents = 1;
            r.max_excess = Some(15.0);
        },
    ),
];

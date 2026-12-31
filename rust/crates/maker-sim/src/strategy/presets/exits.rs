//! Sells a large excess at once near the end.

use super::{preset, Preset};
use crate::strategy::variant::Rules;

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
    r.max_excess = Some(15.0);
    r.pair_cap = 97;
    r.exit_excess_orders = 2.0;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "sell-excess-60s-loss-3",
        "Sell excess 60s loss 3",
        "Sells a large excess at once in the last 60 seconds if it loses 3 cents at most.",
        |r| {
            base(r);
            r.exit_last_seconds = 60;
            r.exit_loss_cents = 3;
        },
    ),
    preset(
        "sell-excess-120s-loss-3",
        "Sell excess 120s loss 3",
        "Sells a large excess at once in the last 120 seconds if it loses 3 cents at most.",
        |r| {
            base(r);
            r.exit_last_seconds = 120;
            r.exit_loss_cents = 3;
        },
    ),
    preset(
        "sell-excess-60s-loss-5",
        "Sell excess 60s loss 5",
        "Sells a large excess at once in the last 60 seconds if it loses 5 cents at most.",
        |r| {
            base(r);
            r.exit_last_seconds = 60;
            r.exit_loss_cents = 5;
        },
    ),
    preset(
        "sell-excess-30s-loss-5",
        "Sell excess 30s loss 5",
        "Sells a large excess at once in the last 30 seconds if it loses 5 cents at most.",
        |r| {
            base(r);
            r.exit_last_seconds = 30;
            r.exit_loss_cents = 5;
        },
    ),
];

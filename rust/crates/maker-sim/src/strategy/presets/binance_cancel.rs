//! Cancels orders when Binance moves.

use super::{preset, Preset};
use crate::strategy::variant::Rules;

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "binance-cancel-3bps",
        "Binance cancel 3bps",
        "Cancels the losing side when Binance moves 3 basis points.",
        |r| {
            base(r);
            r.binance_cancel_bps = 3.0;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-5bps",
        "Binance cancel 5bps",
        "Cancels the losing side when Binance moves 5 basis points.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-8bps",
        "Binance cancel 8bps",
        "Cancels the losing side when Binance moves 8 basis points.",
        |r| {
            base(r);
            r.binance_cancel_bps = 8.0;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-5bps-block-3s",
        "Binance 5bps block 3s",
        "Cancels on a 5 basis point Binance move and stays off that side for 3 seconds.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.binance_block_ms = 3000;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-5bps-block-500ms",
        "Binance 5bps block 500ms",
        "Cancels on a 5 basis point Binance move and stays off that side for half a second.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.binance_block_ms = 500;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-oracle-cancel-5bps",
        "Binance oracle cancel 5bps",
        "Cancels the losing side on oracle moves and on 5 basis point Binance moves.",
        |r| {
            base(r);
            r.cancel_on_oracle_move = true;
            r.binance_cancel_bps = 5.0;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "lagging-2c-binance-cancel",
        "Lagging 2c Binance cancel",
        "Bids two cents higher on the lagging side and cancels on Binance moves.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.max_excess = Some(15.0);
            r.lagging_step_up = 2;
        },
    ),
    preset(
        "one-over-binance-cancel",
        "One over Binance cancel",
        "Bids one cent over the best bid and cancels on Binance moves.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.offset_cents = 1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "excess-25-binance-cancel",
        "Excess 25 Binance cancel",
        "Allows 25 shares of excess and cancels on Binance moves.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.max_excess = Some(25.0);
        },
    ),
    preset(
        "binance-cancel-reversed",
        "Binance cancel reversed",
        "Cancels the winning side on Binance moves, as a comparison.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.binance_cancel_reversed = true;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-2bps",
        "Binance cancel 2bps",
        "Cancels the losing side when Binance moves 2 basis points.",
        |r| {
            base(r);
            r.binance_cancel_bps = 2.0;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-12bps",
        "Binance cancel 12bps",
        "Cancels the losing side when Binance moves 12 basis points.",
        |r| {
            base(r);
            r.binance_cancel_bps = 12.0;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-5bps-1s",
        "Binance cancel 5bps 1s",
        "Cancels on a 5 basis point move within 1 second.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.binance_window_seconds = 1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-3bps-1s",
        "Binance cancel 3bps 1s",
        "Cancels on a 3 basis point move within 1 second.",
        |r| {
            base(r);
            r.binance_cancel_bps = 3.0;
            r.binance_window_seconds = 1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-5bps-5s",
        "Binance cancel 5bps 5s",
        "Cancels on a 5 basis point move within 5 seconds.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.binance_window_seconds = 5;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-cancel-8bps-5s",
        "Binance cancel 8bps 5s",
        "Cancels on an 8 basis point move within 5 seconds.",
        |r| {
            base(r);
            r.binance_cancel_bps = 8.0;
            r.binance_window_seconds = 5;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "binance-5bps-block-6s",
        "Binance 5bps block 6s",
        "Cancels on a 5 basis point Binance move and stays off that side for 6 seconds.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.binance_block_ms = 6000;
            r.max_excess = Some(15.0);
        },
    ),
];

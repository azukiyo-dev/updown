//! Pair sellers that guard against being sold on one side only.

use super::{preset, Preset};
use crate::strategy::variant::{Rules, Style};

fn base(r: &mut Rules) {
    r.style = Style::PairSeller;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "pairs-excess-stop-5",
        "Pairs excess stop 5",
        "Stops selling a side sold 5 shares more than the other.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
        },
    ),
    preset(
        "pairs-excess-stop-10",
        "Pairs excess stop 10",
        "Stops selling a side sold 10 shares more than the other.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(10.0);
        },
    ),
    preset(
        "pairs-excess-stop-20",
        "Pairs excess stop 20",
        "Stops selling a side sold 20 shares more than the other.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(20.0);
        },
    ),
    preset(
        "pairs-excess-price-5",
        "Pairs excess price 5",
        "Asks one cent more for every 5 shares a side was sold in excess.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_per_cent = Some(5.0);
        },
    ),
    preset(
        "pairs-excess-price-10",
        "Pairs excess price 10",
        "Asks one cent more for every 10 shares a side was sold in excess.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_per_cent = Some(10.0);
        },
    ),
    preset(
        "pairs-binance-cancel-3bps",
        "Pairs Binance cancel 3bps",
        "Cancels the ask at risk when Binance moves 3 basis points.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.binance_cancel_bps = 3.0;
        },
    ),
    preset(
        "pairs-binance-cancel-5bps",
        "Pairs Binance cancel 5bps",
        "Cancels the ask at risk when Binance moves 5 basis points.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.binance_cancel_bps = 5.0;
        },
    ),
    preset(
        "pairs-binance-block-3s",
        "Pairs Binance block 3s",
        "Cancels on Binance moves and stays off that side for 3 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.binance_cancel_bps = 5.0;
            r.binance_block_ms = 3000;
        },
    ),
    preset(
        "pairs-binance-cancel-reversed",
        "Pairs Binance cancel reversed",
        "Cancels the other ask on Binance moves, as a comparison.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.binance_cancel_bps = 5.0;
            r.binance_cancel_reversed = true;
        },
    ),
    preset(
        "pairs-queue-at-most-50",
        "Pairs queue at most 50",
        "Skips a price with more than 50 shares waiting.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_queue_max = Some(50.0);
        },
    ),
    preset(
        "pairs-queue-at-most-100",
        "Pairs queue at most 100",
        "Skips a price with more than 100 shares waiting.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_queue_max = Some(100.0);
        },
    ),
    preset(
        "pairs-queue-at-most-200",
        "Pairs queue at most 200",
        "Skips a price with more than 200 shares waiting.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_queue_max = Some(200.0);
        },
    ),
    preset(
        "pairs-price-500ms-old",
        "Pairs price 500ms old",
        "Joins only a best price that is half a second old.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.price_age_ms = 500;
        },
    ),
    preset(
        "pairs-price-2s-old",
        "Pairs price 2s old",
        "Joins only a best price that is 2 seconds old.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.price_age_ms = 2000;
        },
    ),
    preset(
        "pairs-spread-2",
        "Pairs spread 2",
        "Sells a side only when its spread is 2 cents or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_min_spread = 2;
        },
    ),
    preset(
        "calm-pairs",
        "Calm pairs",
        "Pairs at 1.02 or more together, moved only for a change of 2 cents that lasts 3 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "calm-pairs-binance-cancel",
        "Calm pairs Binance cancel",
        "Calm pairs that cancel on Binance moves.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.binance_cancel_bps = 5.0;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "calm-pairs-excess-stop-10",
        "Calm pairs excess stop 10",
        "Calm pairs that stop selling a side 10 shares ahead.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_sum_over_dollar = 2;
            r.sold_excess_stop = Some(10.0);
        },
    ),
    preset(
        "calm-pairs-above-model",
        "Calm pairs above model",
        "Calm pairs that ask at least 2 cents over the model.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_sum_over_dollar = 2;
            r.model_margin = 2;
        },
    ),
    preset(
        "calm-pairs-late-2c-up",
        "Calm pairs late 2c up",
        "Calm pairs that ask 2 cents more in the last 30 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.late_seconds = 30;
            r.ask_sum_over_dollar = 2;
            r.late_ask_offset = 2;
        },
    ),
    preset(
        "calm-pairs-orders-of-10",
        "Calm pairs orders of 10",
        "Calm pairs with orders of 10 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 10.0;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "calm-pairs-1c-over",
        "Calm pairs 1c over",
        "Calm pairs one cent over the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_offset_cents = 1;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "calm-pairs-split-150",
        "Calm pairs split 150",
        "Calm pairs on 150 pairs.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 150.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "calm-pairs-stop-60",
        "Calm pairs stop 60",
        "Calm pairs that stop 60 seconds before the end.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.stop_seconds = 60;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "calm-pairs-all-guards",
        "Calm pairs all guards",
        "Calm pairs with the Binance cancel, the excess stop, the model floor and the late raise.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
            r.binance_cancel_bps = 5.0;
            r.late_seconds = 30;
            r.ask_sum_over_dollar = 2;
            r.late_ask_offset = 2;
            r.model_margin = 2;
            r.sold_excess_stop = Some(10.0);
        },
    ),
    preset(
        "calm-pairs-slow",
        "Calm pairs slow",
        "Calm pairs that look every second and wait 10 seconds.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 10000;
            r.ask_sum_over_dollar = 2;
        },
    ),
];

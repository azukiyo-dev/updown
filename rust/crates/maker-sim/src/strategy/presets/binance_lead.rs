//! Follows a Binance move, or waits for a quiet moment.

use super::{preset, Preset};
use crate::strategy::variant::{Anchor, Rules};

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
    r.max_excess = Some(15.0);
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "binance-lead-3bps",
        "Binance lead 3bps",
        "After a 3 basis point Binance move, bids only the side it favors.",
        |r| {
            base(r);
            r.lead_bps = 3.0;
        },
    ),
    preset(
        "binance-lead-5bps",
        "Binance lead 5bps",
        "After a 5 basis point Binance move, bids only the side it favors.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
        },
    ),
    preset(
        "binance-lead-8bps",
        "Binance lead 8bps",
        "After an 8 basis point Binance move, bids only the side it favors.",
        |r| {
            base(r);
            r.lead_bps = 8.0;
        },
    ),
    preset(
        "binance-lead-one-over",
        "Binance lead one over",
        "Bids the side Binance favors one cent over the best bid.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.lead_step_up = 1;
        },
    ),
    preset(
        "binance-lead-two-over",
        "Binance lead two over",
        "Bids the side Binance favors two cents over the best bid.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.lead_step_up = 2;
        },
    ),
    preset(
        "binance-lead-5bps-1s",
        "Binance lead 5bps 1s",
        "Follows a 5 basis point Binance move within 1 second.",
        |r| {
            base(r);
            r.binance_window_seconds = 1;
            r.lead_bps = 5.0;
        },
    ),
    preset(
        "binance-lead-5bps-5s",
        "Binance lead 5bps 5s",
        "Follows a 5 basis point Binance move within 5 seconds.",
        |r| {
            base(r);
            r.binance_window_seconds = 5;
            r.lead_bps = 5.0;
        },
    ),
    preset(
        "binance-lead-and-cancel",
        "Binance lead and cancel",
        "Bids only the side Binance favors and cancels the other one.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.lead_bps = 5.0;
        },
    ),
    preset(
        "binance-lead-reversed",
        "Binance lead reversed",
        "Bids the side Binance moves against, as a comparison.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.lead_reversed = true;
        },
    ),
    preset(
        "model-bids-binance-lead",
        "Model bids Binance lead",
        "Model bids on the side Binance favors.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.anchor = Anchor::Model;
        },
    ),
    preset(
        "model-gap-5-binance-spot-lead",
        "Model gap 5 Binance spot lead",
        "Model with the Binance price and a 5 cent gap, on the side Binance favors.",
        |r| {
            base(r);
            r.binance_spot = true;
            r.lead_bps = 5.0;
            r.anchor = Anchor::Model;
            r.model_gap_cents = 5;
        },
    ),
    preset(
        "lagging-2c-binance-lead",
        "Lagging 2c Binance lead",
        "Bids two cents higher on the lagging side, following Binance moves.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.lagging_step_up = 2;
        },
    ),
    preset(
        "bids-at-most-50-binance-lead",
        "Bids at most 50 Binance lead",
        "Bids up to 50 cents, following Binance moves.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.price_ceiling = 50;
        },
    ),
    preset(
        "one-over-binance-lead",
        "One over Binance lead",
        "Bids one cent over the best bid, following Binance moves.",
        |r| {
            base(r);
            r.lead_bps = 5.0;
            r.offset_cents = 1;
        },
    ),
    preset(
        "binance-calm-3bps",
        "Binance calm 3bps",
        "Bids only while Binance moves less than 3 basis points.",
        |r| {
            base(r);
            r.calm_bps = 3.0;
        },
    ),
    preset(
        "binance-calm-5bps",
        "Binance calm 5bps",
        "Bids only while Binance moves less than 5 basis points.",
        |r| {
            base(r);
            r.calm_bps = 5.0;
        },
    ),
    preset(
        "binance-calm-8bps",
        "Binance calm 8bps",
        "Bids only while Binance moves less than 8 basis points.",
        |r| {
            base(r);
            r.calm_bps = 8.0;
        },
    ),
    preset(
        "binance-calm-and-cancel",
        "Binance calm and cancel",
        "Bids while Binance is quiet and cancels the losing side when it is not.",
        |r| {
            base(r);
            r.binance_cancel_bps = 5.0;
            r.calm_bps = 5.0;
        },
    ),
    preset(
        "binance-calm-5bps-5s",
        "Binance calm 5bps 5s",
        "Bids only while Binance moves less than 5 basis points over 5 seconds.",
        |r| {
            base(r);
            r.binance_window_seconds = 5;
            r.calm_bps = 5.0;
        },
    ),
];

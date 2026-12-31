//! Prices worked out from the oracle.

use super::{preset, Preset};
use crate::strategy::variant::{Anchor, Rules};

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "model-bids-and-asks",
        "Model bids and asks",
        "Bids one cent under the model when it disagrees with the book and offers shares over it.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.model_gap_cents = 3;
            r.sells = true;
            r.sells_at_model = true;
        },
    ),
    preset(
        "model-bids",
        "Model bids",
        "Bids one cent under the price model on both sides.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "model-bids-on-moves",
        "Model bids on moves",
        "Bids one cent under the model and moves when the weighted middle price moves.",
        |r| {
            base(r);
            r.on_price_move = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "oracle-steps-bids",
        "Oracle steps bids",
        "Bids from a price that moves one cent for each 10 dollars the oracle is from the start.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::OracleSteps;
            r.max_excess = Some(15.0);
            r.oracle_step = 10.0;
        },
    ),
    preset(
        "model-bids-asks-gap-5",
        "Model bids asks gap 5",
        "Bids and asks around the model when it is 5 cents away from the book.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.model_gap_cents = 5;
            r.sells = true;
            r.sells_at_model = true;
        },
    ),
    preset(
        "model-bids-asks-stop-90",
        "Model bids asks stop 90",
        "Bids and asks around the model, stopping 90 seconds before the end.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.stop_seconds = 90;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.model_gap_cents = 3;
            r.sells = true;
            r.sells_at_model = true;
        },
    ),
    preset(
        "model-stop-at-90s",
        "Model stop at 90s",
        "Model bids that stop 90 seconds before the end.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.stop_seconds = 90;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "model-excess-at-most-5",
        "Model excess at most 5",
        "Model bids with 5 shares of excess at most.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(5.0);
        },
    ),
    preset(
        "model-one-cent-under",
        "Model one cent under",
        "Bids two cents under the price model on both sides.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.offset_cents = -1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "weighted-stop-at-90s",
        "Weighted stop at 90s",
        "Bids under the weighted middle price and stops 90 seconds before the end.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.stop_seconds = 90;
            r.anchor = Anchor::WeightedMiddle;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "weighted-one-cent-under",
        "Weighted one cent under",
        "Bids two cents under the weighted middle price.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::WeightedMiddle;
            r.offset_cents = -1;
            r.max_excess = Some(15.0);
        },
    ),
    preset(
        "losing-side-1c-lower",
        "Losing side 1c lower",
        "Bids one cent lower on the side the model says will lose.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.losing_side_step_back = 1;
        },
    ),
    preset(
        "losing-side-2c-lower",
        "Losing side 2c lower",
        "Bids two cents lower on the side the model says will lose.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.losing_side_step_back = 2;
        },
    ),
    preset(
        "losing-side-3c-lower",
        "Losing side 3c lower",
        "Bids three cents lower on the side the model says will lose.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.losing_side_step_back = 3;
        },
    ),
    preset(
        "model-losing-side-2c-lower",
        "Model losing side 2c lower",
        "Model bids that are two cents lower on the losing side.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.losing_side_step_back = 2;
        },
    ),
    preset(
        "losing-side-half-size",
        "Losing side half size",
        "Halves the orders on the side the model says will lose.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.losing_side_half_size = true;
        },
    ),
    preset(
        "losing-side-lower-and-half",
        "Losing side lower and half",
        "Bids two cents lower and half the size on the side the model says will lose.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.losing_side_step_back = 2;
            r.losing_side_half_size = true;
        },
    ),
    preset(
        "losing-side-lower-stop-90",
        "Losing side lower stop 90",
        "Bids lower on the losing side and stops 90 seconds before the end.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.stop_seconds = 90;
            r.max_excess = Some(15.0);
            r.losing_side_step_back = 2;
        },
    ),
    preset(
        "model-gap-3",
        "Model gap 3",
        "Model bids only when model and book differ by 3 cents.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.model_gap_cents = 3;
        },
    ),
    preset(
        "model-gap-5",
        "Model gap 5",
        "Model bids only when model and book differ by 5 cents.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.model_gap_cents = 5;
        },
    ),
    preset(
        "model-gap-8",
        "Model gap 8",
        "Model bids only when model and book differ by 8 cents.",
        |r| {
            base(r);
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.model_gap_cents = 8;
        },
    ),
];

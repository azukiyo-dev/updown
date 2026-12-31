//! Splits dollars into pairs and only sells.

use super::{preset, Preset};
use crate::strategy::variant::{Anchor, Rules};

fn base(r: &mut Rules) {
    r.on_book_change = true;
    r.min_spread = 99;
    r.sells = true;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "split-sell-at-model",
        "Split sell at model",
        "Splits dollars into 20 pairs and asks the model price plus 2 cents.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 20.0;
            r.sells_at_model = true;
        },
    ),
    preset(
        "split-sell-above-cost",
        "Split sell above cost",
        "Splits dollars into 20 pairs and asks its cost plus 2 cents.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 20.0;
            r.anchor = Anchor::Model;
        },
    ),
    preset(
        "split-sell-at-model-plus-1",
        "Split sell at model plus 1",
        "Splits into 20 pairs and asks the model price plus 1 cent.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 20.0;
            r.sale_margin = 1;
            r.sells_at_model = true;
        },
    ),
    preset(
        "split-sell-at-model-plus-3",
        "Split sell at model plus 3",
        "Splits into 20 pairs and asks the model price plus 3 cents.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 20.0;
            r.sale_margin = 3;
            r.sells_at_model = true;
        },
    ),
    preset(
        "split-sell-at-model-plus-4",
        "Split sell at model plus 4",
        "Splits into 20 pairs and asks the model price plus 4 cents.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 20.0;
            r.sale_margin = 4;
            r.sells_at_model = true;
        },
    ),
    preset(
        "split-10-sell-at-model",
        "Split 10 sell at model",
        "Splits into 10 pairs and asks the model price plus 2 cents.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 10.0;
            r.sells_at_model = true;
        },
    ),
    preset(
        "split-sell-at-model-250ms",
        "Split sell at model 250ms",
        "Asks the model price plus 2 cents and moves every 250 milliseconds.",
        |r| {
            base(r);
            r.split_pairs = 20.0;
            r.sells_at_model = true;
        },
    ),
];

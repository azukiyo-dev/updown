//! Bids allowed only at some prices.

use super::{preset, Preset};
use crate::strategy::variant::Rules;

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
    r.max_excess = Some(15.0);
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "bids-at-most-50",
        "Bids at most 50",
        "Never bids over 50 cents.",
        |r| {
            base(r);
            r.price_ceiling = 50;
        },
    ),
    preset(
        "bids-at-most-60",
        "Bids at most 60",
        "Never bids over 60 cents.",
        |r| {
            base(r);
            r.price_ceiling = 60;
        },
    ),
    preset(
        "bids-at-most-65",
        "Bids at most 65",
        "Never bids over 65 cents.",
        |r| {
            base(r);
            r.price_ceiling = 65;
        },
    ),
    preset(
        "bids-at-most-65-late-35",
        "Bids at most 65 late 35",
        "Bids up to 65 cents, then up to 35 cents in the last 200 seconds.",
        |r| {
            base(r);
            r.late_seconds = 200;
            r.price_ceiling = 65;
            r.late_price_ceiling = Some(35);
        },
    ),
    preset(
        "bids-at-most-65-stop-30",
        "Bids at most 65 stop 30",
        "Bids up to 65 cents and stops 30 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 30;
            r.price_ceiling = 65;
        },
    ),
    preset(
        "bids-at-most-35",
        "Bids at most 35",
        "Only bids at 35 cents or less.",
        |r| {
            base(r);
            r.price_ceiling = 35;
        },
    ),
    preset(
        "bids-at-most-35-stop-60",
        "Bids at most 35 stop 60",
        "Only bids at 35 cents or less and stops 60 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 60;
            r.price_ceiling = 35;
        },
    ),
    preset(
        "middle-prices-early",
        "Middle prices early",
        "Bids between 35 and 65 cents until 200 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 200;
            r.price_floor = 35;
            r.price_ceiling = 65;
        },
    ),
    preset(
        "bids-at-least-65",
        "Bids at least 65",
        "Only bids at 65 cents or more, as a comparison.",
        |r| {
            base(r);
            r.price_floor = 65;
        },
    ),
    preset(
        "bids-at-most-65-lagging-up",
        "Bids at most 65 lagging up",
        "Bids up to 65 cents and one cent higher on the side that holds less.",
        |r| {
            base(r);
            r.lagging_step_up = 1;
            r.price_ceiling = 65;
        },
    ),
];

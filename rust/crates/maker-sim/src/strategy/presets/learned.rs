//! Stops bidding where buying has lost money.

use super::{preset, Preset};
use crate::strategy::variant::{Anchor, Learning, Rules};

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
    r.max_excess = Some(15.0);
    r.pair_cap = 97;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "learn-bids",
        "Learn bids",
        "Stops bidding in the zones of time and price that lost money after 5 results.",
        |r| {
            base(r);
            r.learning = Some(Learning {
                results: 5,
                least_cents: 0,
                reversed: false,
            });
        },
    ),
    preset(
        "learn-bids-at-least-1c",
        "Learn bids at least 1c",
        "Bids a zone only if it has paid at least 1 cent a share.",
        |r| {
            base(r);
            r.learning = Some(Learning {
                results: 5,
                least_cents: 1,
                reversed: false,
            });
        },
    ),
    preset(
        "learn-bids-at-least-2c",
        "Learn bids at least 2c",
        "Bids a zone only if it has paid at least 2 cents a share.",
        |r| {
            base(r);
            r.learning = Some(Learning {
                results: 5,
                least_cents: 2,
                reversed: false,
            });
        },
    ),
    preset(
        "learn-after-20-results",
        "Learn after 20 results",
        "Judges a zone only after 20 results.",
        |r| {
            base(r);
            r.learning = Some(Learning {
                results: 20,
                least_cents: 0,
                reversed: false,
            });
        },
    ),
    preset(
        "learn-tolerant",
        "Learn tolerant",
        "Drops only the zones that lost more than 2 cents a share.",
        |r| {
            base(r);
            r.learning = Some(Learning {
                results: 5,
                least_cents: -2,
                reversed: false,
            });
        },
    ),
    preset(
        "learn-lagging-up",
        "Learn lagging up",
        "Learns its zones and bids one cent higher on the side that holds less.",
        |r| {
            base(r);
            r.lagging_step_up = 1;
            r.learning = Some(Learning {
                results: 5,
                least_cents: 0,
                reversed: false,
            });
        },
    ),
    preset(
        "learn-reversed",
        "Learn reversed",
        "Bids only in the zones that lost, as a comparison.",
        |r| {
            base(r);
            r.learning = Some(Learning {
                results: 5,
                least_cents: 0,
                reversed: true,
            });
        },
    ),
    preset(
        "learn-model-bids",
        "Learn model bids",
        "Model bids that learn which zones to skip.",
        |r| {
            base(r);
            r.anchor = Anchor::Model;
            r.learning = Some(Learning {
                results: 5,
                least_cents: 0,
                reversed: false,
            });
        },
    ),
];

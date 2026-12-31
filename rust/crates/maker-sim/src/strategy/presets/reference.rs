//! The inventory style with one thing changed.

use super::{preset, Preset};
use crate::strategy::variant::{Exposure, Lean, Rules, Style};

fn base(r: &mut Rules) {
    r.style = Style::Inventory;
    r.every_ms = 1000;
    r.on_book_change = true;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "inventory-no-limit",
        "Inventory no limit",
        "The inventory style with no limit on the excess and pairs bought up to a full dollar.",
        base,
    ),
    preset(
        "inventory-variance",
        "Inventory variance",
        "The inventory style that weighs an excess by how uncertain its side still is.",
        |r| {
            base(r);
            r.max_excess = Some(10.0);
            r.pair_cap = 97;
            r.exposure = Exposure::Uncertainty;
        },
    ),
    preset(
        "inventory-lean",
        "Inventory lean",
        "The inventory style that also steps back on the heavy side and closes in on the light one.",
        |r| {
            base(r);
            r.max_excess = Some(10.0);
            r.pair_cap = 97;
            r.lean = Some(Lean { silent_over_orders: 3.0, closer_cents: 2.0 });
        },
    ),
    preset(
        "inventory-variance-wider",
        "Inventory variance wider",
        "The inventory style that weighs by uncertainty and widens the spread of the heavy side.",
        |r| {
            base(r);
            r.max_excess = Some(10.0);
            r.pair_cap = 97;
            r.exposure = Exposure::Uncertainty;
            r.wider_on_excess = true;
        },
    ),
];

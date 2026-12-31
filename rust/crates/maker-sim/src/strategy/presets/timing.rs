//! When to quote in a market, and what changes late.

use super::{preset, Preset};
use crate::strategy::variant::Rules;

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
    r.max_excess = Some(15.0);
}

pub const PRESETS: &[Preset] = &[
    preset(
        "stop-at-60s",
        "Stop at 60s",
        "Two-sided quotes that stop 60 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 60;
            r.pair_cap = 97;
        },
    ),
    preset(
        "stop-at-90s",
        "Stop at 90s",
        "Two-sided quotes that stop 90 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 90;
            r.pair_cap = 97;
        },
    ),
    preset(
        "stop-at-120s",
        "Stop at 120s",
        "Two-sided quotes that stop 120 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 120;
            r.pair_cap = 97;
        },
    ),
    preset(
        "stop-at-150s",
        "Stop at 150s",
        "Two-sided quotes that stop halfway through a 5 minute market.",
        |r| {
            base(r);
            r.stop_seconds = 150;
            r.pair_cap = 97;
        },
    ),
    preset(
        "between-240s-and-60s",
        "Between 240s and 60s",
        "Two-sided quotes only between 240 and 60 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 60;
            r.start_seconds = Some(240);
            r.pair_cap = 97;
        },
    ),
    preset(
        "between-200s-and-100s",
        "Between 200s and 100s",
        "Two-sided quotes only between 200 and 100 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 100;
            r.start_seconds = Some(200);
            r.pair_cap = 97;
        },
    ),
    preset(
        "between-270s-and-30s",
        "Between 270s and 30s",
        "Two-sided quotes only between 270 and 30 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 30;
            r.start_seconds = Some(270);
            r.pair_cap = 97;
        },
    ),
    preset(
        "between-180s-and-100s",
        "Between 180s and 100s",
        "Two-sided quotes only between 180 and 100 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 100;
            r.start_seconds = Some(180);
            r.pair_cap = 97;
        },
    ),
    preset(
        "oracle-stop-at-90s",
        "Oracle stop at 90s",
        "Cancels the losing side when the oracle moves and stops 90 seconds before the end.",
        |r| {
            base(r);
            r.stop_seconds = 90;
            r.cancel_on_oracle_move = true;
            r.pair_cap = 97;
        },
    ),
    preset(
        "late-1c-lower",
        "Late 1c lower",
        "Two-sided quotes that bid 1 cent lower in the last 90 seconds.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.late_offset_cents = -1;
        },
    ),
    preset(
        "late-2c-lower",
        "Late 2c lower",
        "Two-sided quotes that bid 2 cents lower in the last 90 seconds.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.late_offset_cents = -2;
        },
    ),
    preset(
        "late-3c-lower",
        "Late 3c lower",
        "Two-sided quotes that bid 3 cents lower in the last 90 seconds.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.late_offset_cents = -3;
        },
    ),
    preset(
        "late-2c-lower-from-150s",
        "Late 2c lower from 150s",
        "Two-sided quotes that bid 2 cents lower in the last 150 seconds.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.late_offset_cents = -2;
            r.late_seconds = 150;
        },
    ),
    preset(
        "then-favorite-85-at-90s",
        "Then favorite 85 at 90s",
        "Two-sided quotes, then from 90 seconds left only the side at 85 cents or more.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.favorite_cents = 85;
            r.favorite_from_seconds = Some(90);
        },
    ),
    preset(
        "then-favorite-75-at-120s",
        "Then favorite 75 at 120s",
        "Two-sided quotes, then from 120 seconds left only the side at 75 cents or more.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.favorite_cents = 75;
            r.favorite_from_seconds = Some(120);
        },
    ),
    preset(
        "then-favorite-90-at-60s",
        "Then favorite 90 at 60s",
        "Two-sided quotes, then from 60 seconds left only the side at 90 cents or more.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.favorite_cents = 90;
            r.favorite_from_seconds = Some(60);
        },
    ),
    preset(
        "first-half-pair-93",
        "First half pair 93",
        "Two-sided quotes in the first half of a market, with pairs bought at 93 cents at most.",
        |r| {
            base(r);
            r.stop_seconds = 150;
            r.pair_cap = 93;
        },
    ),
];

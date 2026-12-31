//! The price model reads Binance ahead of the oracle.

use super::{preset, Preset};
use crate::strategy::variant::{Anchor, Learning, Rules, Style};

fn base(r: &mut Rules) {
    r.binance_spot = true;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "model-bids-binance-spot",
        "Model bids Binance spot",
        "Same as model-bids, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "model-gap-3-binance-spot",
        "Model gap 3 Binance spot",
        "Same as model-gap-3, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 3;
        },
    ),
    preset(
        "model-gap-5-binance-spot",
        "Model gap 5 Binance spot",
        "Same as model-gap-5, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 5;
        },
    ),
    preset(
        "model-gap-8-binance-spot",
        "Model gap 8 Binance spot",
        "Same as model-gap-8, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 8;
        },
    ),
    preset(
        "model-bids-asks-gap-5-binance-spot",
        "Model bids asks gap 5 Binance spot",
        "Same as model-bids-asks-gap-5, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 5;
            r.sells = true;
            r.sells_at_model = true;
        },
    ),
    preset(
        "model-favorite-65-binance-spot",
        "Model favorite 65 Binance spot",
        "Same as model-favorite-65, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 65;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "then-favorite-85-at-90s-binance-spot",
        "Then favorite 85 at 90s Binance spot",
        "Same as then-favorite-85-at-90s, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.favorite_cents = 85;
            r.favorite_from_seconds = Some(90);
        },
    ),
    preset(
        "model-favorite-97-last-15s-binance-spot",
        "Model favorite 97 last 15s Binance spot",
        "Same as model-favorite-97-last-15s, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 1;
            r.start_seconds = Some(15);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 97;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-gap-5-binance-spot-cancel",
        "Model gap 5 Binance spot cancel",
        "Model with the Binance price, a 5 cent gap, and cancels on Binance moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.binance_cancel_bps = 5.0;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 5;
        },
    ),
    preset(
        "model-gap-8-binance-spot-cancel",
        "Model gap 8 Binance spot cancel",
        "Model with the Binance price, an 8 cent gap, and cancels on Binance moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.binance_cancel_bps = 5.0;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 8;
        },
    ),
    preset(
        "model-bids-binance-spot-cancel",
        "Model bids Binance spot cancel",
        "Model bids with the Binance price that cancel on Binance moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.binance_cancel_bps = 5.0;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "model-bids-and-asks-binance-spot",
        "Model bids and asks Binance spot",
        "Same as model-bids-and-asks, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.anchor = Anchor::Model;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.model_gap_cents = 3;
            r.sells = true;
            r.sells_at_model = true;
        },
    ),
    preset(
        "open-favorite-60-first-60s-binance-spot",
        "Open favorite 60 first 60s Binance spot",
        "Same as open-favorite-60-first-60s, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 240;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-55-first-30s-binance-spot",
        "Open favorite 55 first 30s Binance spot",
        "Same as open-favorite-55-first-30s, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 270;
            r.favorite_cents = 55;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-98-last-10s-binance-spot",
        "Model favorite 98 last 10s Binance spot",
        "Same as model-favorite-98-last-10s, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 1;
            r.start_seconds = Some(10);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 98;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-98-last-10s-one-over-binance-spot",
        "Model favorite 98 last 10s one over Binance spot",
        "Same as model-favorite-98-last-10s-one-over, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 1;
            r.start_seconds = Some(10);
            r.cancel_on_oracle_move = true;
            r.offset_cents = 1;
            r.favorite_cents = 98;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "learn-bids-binance-spot",
        "Learn bids Binance spot",
        "Same as learn-bids, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.learning = Some(Learning { results: 5, least_cents: 0, reversed: false });
        },
    ),
    preset(
        "favorite-75-last-180s-binance-spot",
        "Favorite 75 last 180s Binance spot",
        "Same as favorite-75-last-180s, with the model reading the Binance price ahead of the oracle.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.start_seconds = Some(180);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 75;
        },
    ),
    preset(
        "then-favorite-85-binance-spot-cancel",
        "Then favorite 85 Binance spot cancel",
        "The late favorite switch with the Binance price in the model and cancels on Binance moves.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.on_book_change = true;
            r.binance_cancel_bps = 5.0;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.favorite_cents = 85;
            r.favorite_from_seconds = Some(90);
        },
    ),
];

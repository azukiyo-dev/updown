//! Bids on one side only.

use super::{preset, Preset};
use crate::strategy::variant::Style;

pub const PRESETS: &[Preset] = &[
    preset(
        "favorite-60-last-60s",
        "Favorite 60 last 60s",
        "Bids a side whose middle price is 60 cents or more in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
        },
    ),
    preset(
        "favorite-75-last-60s",
        "Favorite 75 last 60s",
        "Bids a side whose middle price is 75 cents or more in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 75;
        },
    ),
    preset(
        "favorite-85-last-60s",
        "Favorite 85 last 60s",
        "Bids a side whose middle price is 85 cents or more in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
        },
    ),
    preset(
        "favorite-85-last-120s",
        "Favorite 85 last 120s",
        "Bids a side whose middle price is 85 cents or more in the last 120 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(120);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
        },
    ),
    preset(
        "favorite-90-last-60s",
        "Favorite 90 last 60s",
        "Bids a side whose middle price is 90 cents or more in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 90;
        },
    ),
    preset(
        "favorite-90-last-120s",
        "Favorite 90 last 120s",
        "Bids a side whose middle price is 90 cents or more in the last 120 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(120);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 90;
        },
    ),
    preset(
        "favorite-85-last-30s",
        "Favorite 85 last 30s",
        "Bids a side whose middle price is 85 cents or more in the last 30 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(30);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
        },
    ),
    preset(
        "favorite-75-last-240s",
        "Favorite 75 last 240s",
        "Bids a side whose middle price is 75 cents or more in the last 240 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(240);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 75;
        },
    ),
    preset(
        "favorite-85-last-60s-size-10",
        "Favorite 85 last 60s size 10",
        "Bids a side at 85 cents or more in the last 60 seconds, with orders of 10 shares.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.order_shares = 10.0;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
        },
    ),
    preset(
        "favorite-85-last-60s-no-cancel",
        "Favorite 85 last 60s no cancel",
        "The same late favorite without cancelling when the oracle moves, as a comparison.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.favorite_cents = 85;
        },
    ),
    preset(
        "model-favorite-75-last-60s",
        "Model favorite 75 last 60s",
        "Bids the side at 75 cents or more by the model in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 75;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-85-last-60s",
        "Model favorite 85 last 60s",
        "Bids the side at 85 cents or more by the model in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-90-last-60s",
        "Model favorite 90 last 60s",
        "Bids the side at 90 cents or more by the model in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 90;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-85-last-120s",
        "Model favorite 85 last 120s",
        "Bids the side at 85 cents or more by the model in the last 120 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(120);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-95-last-45s",
        "Model favorite 95 last 45s",
        "Bids the side at 95 cents or more by the model in the last 45 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(45);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 95;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-55",
        "Model favorite 55",
        "Bids only the side at 55 cents or more, named by the model in the last minute and by the book before.",
        |r| {
            r.style = Style::Favorite;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 55;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-60",
        "Model favorite 60",
        "Bids only the side at 60 cents or more, named by the model in the last minute and by the book before.",
        |r| {
            r.style = Style::Favorite;
            r.cancel_on_oracle_move = true;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-65",
        "Model favorite 65",
        "Bids only the side at 65 cents or more, named by the model in the last minute and by the book before.",
        |r| {
            r.style = Style::Favorite;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 65;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-70",
        "Model favorite 70",
        "Bids only the side at 70 cents or more, named by the model in the last minute and by the book before.",
        |r| {
            r.style = Style::Favorite;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 70;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-85-one-under",
        "Model favorite 85 one under",
        "Bids one cent under the best bid of the model favorite in the last 60 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.offset_cents = -1;
            r.favorite_cents = 85;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-outsider-15-last-60s",
        "Model outsider 15 last 60s",
        "Bids the side the model gives 15 cents or less in the last 60 seconds, as a comparison.",
        |r| {
            r.style = Style::Outsider;
            r.start_seconds = Some(60);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 85;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "favorite-60-last-90s",
        "Favorite 60 last 90s",
        "Bids a side at 60 cents or more in the last 90 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(90);
            r.cancel_on_oracle_move = true;
        },
    ),
    preset(
        "favorite-75-last-180s",
        "Favorite 75 last 180s",
        "Bids a side at 75 cents or more in the last 180 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.start_seconds = Some(180);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 75;
        },
    ),
    preset(
        "open-favorite-55-first-15s",
        "Open favorite 55 first 15s",
        "Bids a side at 55 cents or more in the first 15 seconds of a market and then holds it.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 285;
            r.favorite_cents = 55;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-55-first-30s",
        "Open favorite 55 first 30s",
        "Bids a side at 55 cents or more in the first 30 seconds of a market and then holds it.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 270;
            r.favorite_cents = 55;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-55-first-60s",
        "Open favorite 55 first 60s",
        "Bids a side at 55 cents or more in the first 60 seconds of a market and then holds it.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 240;
            r.favorite_cents = 55;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-60-first-15s",
        "Open favorite 60 first 15s",
        "Bids a side at 60 cents or more in the first 15 seconds of a market and then holds it.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 285;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-65-first-15s",
        "Open favorite 65 first 15s",
        "Bids a side at 65 cents or more in the first 15 seconds of a market and then holds it.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 285;
            r.favorite_cents = 65;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-60-first-60s",
        "Open favorite 60 first 60s",
        "Bids a side at 60 cents or more in the first 60 seconds of a market and then holds it.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 240;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "open-favorite-55-first-15s-cancel",
        "Open favorite 55 first 15s cancel",
        "The 15 second opening favorite that also cancels when the oracle moves.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 285;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 55;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-97-last-15s",
        "Model favorite 97 last 15s",
        "Bids an almost sure side, 97 cents by the model, in the last 15 seconds.",
        |r| {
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
        "model-favorite-98-last-10s",
        "Model favorite 98 last 10s",
        "Bids an almost sure side, 98 cents by the model, in the last 10 seconds.",
        |r| {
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
        "model-favorite-98-last-5s",
        "Model favorite 98 last 5s",
        "Bids an almost sure side, 98 cents by the model, in the last 5 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 1;
            r.start_seconds = Some(5);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 98;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-95-last-20s",
        "Model favorite 95 last 20s",
        "Bids an almost sure side, 95 cents by the model, in the last 20 seconds.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 1;
            r.start_seconds = Some(20);
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 95;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-98-last-10s-size-20",
        "Model favorite 98 last 10s size 20",
        "Bids an almost sure side in the last 10 seconds with orders of 20 shares.",
        |r| {
            r.style = Style::Favorite;
            r.on_book_change = true;
            r.stop_seconds = 1;
            r.start_seconds = Some(10);
            r.order_shares = 20.0;
            r.cancel_on_oracle_move = true;
            r.favorite_cents = 98;
            r.favorite_by_model = true;
        },
    ),
    preset(
        "model-favorite-98-last-10s-one-over",
        "Model favorite 98 last 10s one over",
        "Bids one cent over the best bid of an almost sure side in the last 10 seconds.",
        |r| {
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
];

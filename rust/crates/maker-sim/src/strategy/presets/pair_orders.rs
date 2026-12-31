//! Where, how large and how often a pair seller asks.

use super::{preset, Preset};
use crate::strategy::variant::{Rules, SellAs, Style};

fn base(r: &mut Rules) {
    r.style = Style::PairSeller;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "pairs-at-ask",
        "Pairs at ask",
        "Splits 100 pairs and asks both sides at the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-1c-over-ask",
        "Pairs 1c over ask",
        "Asks one cent over the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_offset_cents = 1;
        },
    ),
    preset(
        "pairs-2c-over-ask",
        "Pairs 2c over ask",
        "Asks two cents over the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_offset_cents = 2;
        },
    ),
    preset(
        "pairs-3c-over-ask",
        "Pairs 3c over ask",
        "Asks three cents over the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_offset_cents = 3;
        },
    ),
    preset(
        "pairs-1c-under-ask",
        "Pairs 1c under ask",
        "Asks one cent under the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_offset_cents = -1;
        },
    ),
    preset(
        "pairs-sum-102",
        "Pairs sum 102",
        "Keeps both asks together at 1.02 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_sum_over_dollar = 2;
        },
    ),
    preset(
        "pairs-sum-103",
        "Pairs sum 103",
        "Keeps both asks together at 1.03 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_sum_over_dollar = 3;
        },
    ),
    preset(
        "pairs-sum-104",
        "Pairs sum 104",
        "Keeps both asks together at 1.04 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_sum_over_dollar = 4;
        },
    ),
    preset(
        "pairs-orders-of-2",
        "Pairs orders of 2",
        "Sells pairs with orders of 2 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 2.0;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-orders-of-10",
        "Pairs orders of 10",
        "Sells pairs with orders of 10 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 10.0;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-orders-of-20",
        "Pairs orders of 20",
        "Sells pairs with orders of 20 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 20.0;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-all-at-once",
        "Pairs all at once",
        "Offers everything it holds in one ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sell_as = SellAs::All;
        },
    ),
    preset(
        "pairs-ladder",
        "Pairs ladder",
        "Offers orders of 5 shares at each price going up.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sell_as = SellAs::Ladder;
        },
    ),
    preset(
        "pairs-ladder-of-10",
        "Pairs ladder of 10",
        "Offers orders of 10 shares at each price going up.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 10.0;
            r.split_pairs = 100.0;
            r.sell_as = SellAs::Ladder;
        },
    ),
    preset("pairs-split-50", "Pairs split 50", "Sells 50 pairs.", |r| {
        base(r);
        r.every_ms = 500;
        r.split_pairs = 50.0;
    }),
    preset(
        "pairs-split-150",
        "Pairs split 150",
        "Sells 150 pairs.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 150.0;
        },
    ),
    preset(
        "pairs-from-240s",
        "Pairs from 240s",
        "Sells only in the last 240 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.start_seconds = Some(240);
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-from-180s",
        "Pairs from 180s",
        "Sells only in the last 180 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.start_seconds = Some(180);
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-from-120s",
        "Pairs from 120s",
        "Sells only in the last 120 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.start_seconds = Some(120);
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-stop-90",
        "Pairs stop 90",
        "Stops selling 90 seconds before the end.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.stop_seconds = 90;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-every-50ms",
        "Pairs every 50ms",
        "Moves its asks on a 50 millisecond clock.",
        |r| {
            base(r);
            r.every_ms = 50;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-every-100ms",
        "Pairs every 100ms",
        "Moves its asks on a 100 millisecond clock.",
        |r| {
            base(r);
            r.every_ms = 100;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-every-50ms-patient",
        "Pairs every 50ms patient",
        "Looks every 50 milliseconds and moves only for a change of 2 cents that lasts 1 second.",
        |r| {
            base(r);
            r.every_ms = 50;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 1000;
        },
    ),
    preset(
        "pairs-every-100ms-patient",
        "Pairs every 100ms patient",
        "Looks every 100 milliseconds and moves only for a change of 2 cents that lasts 1 second.",
        |r| {
            base(r);
            r.every_ms = 100;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 1000;
        },
    ),
    preset(
        "pairs-every-250ms",
        "Pairs every 250ms",
        "Moves its asks on a 250 millisecond clock.",
        |r| {
            base(r);
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-every-1s",
        "Pairs every 1s",
        "Moves its asks every second.",
        |r| {
            base(r);
            r.every_ms = 1000;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-every-2s",
        "Pairs every 2s",
        "Moves its asks every 2 seconds.",
        |r| {
            base(r);
            r.every_ms = 2000;
            r.split_pairs = 100.0;
        },
    ),
    preset(
        "pairs-keep-1c",
        "Pairs keep 1c",
        "Keeps an ask that is only one cent off.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
        },
    ),
    preset(
        "pairs-keep-2c",
        "Pairs keep 2c",
        "Keeps an ask that is two cents off at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 2;
        },
    ),
    preset(
        "pairs-wait-1s",
        "Pairs wait 1s",
        "Moves an ask only when the change lasts 1 second.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.change_after_ms = 1000;
        },
    ),
    preset(
        "pairs-wait-3s",
        "Pairs wait 3s",
        "Moves an ask only when the change lasts 3 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.change_after_ms = 3000;
        },
    ),
    preset(
        "pairs-wait-10s",
        "Pairs wait 10s",
        "Moves an ask only when the change lasts 10 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.change_after_ms = 10000;
        },
    ),
    preset(
        "pairs-keep-1c-wait-3s",
        "Pairs keep 1c wait 3s",
        "Moves only for a change of 2 cents that lasts 3 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 3000;
        },
    ),
    preset(
        "pairs-keep-2c-wait-3s",
        "Pairs keep 2c wait 3s",
        "Moves only for a change of 3 cents that lasts 3 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 2;
            r.change_after_ms = 3000;
        },
    ),
    preset(
        "pairs-keep-1c-wait-10s",
        "Pairs keep 1c wait 10s",
        "Moves only for a change of 2 cents that lasts 10 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 1;
            r.change_after_ms = 10000;
        },
    ),
    preset(
        "pairs-never-move",
        "Pairs never move",
        "Leaves each ask until it trades or the market ends.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 98;
        },
    ),
];

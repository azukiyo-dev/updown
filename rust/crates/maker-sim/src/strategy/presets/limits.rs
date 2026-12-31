//! What bounds the bids.

use super::{preset, Preset};
use crate::strategy::variant::{Rules, Skew};

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "pair-at-most-90",
        "Pair at most 90",
        "Two-sided quotes that pay 90 cents at most for a pair.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 90;
        },
    ),
    preset(
        "pair-at-most-93",
        "Pair at most 93",
        "Two-sided quotes that pay 93 cents at most for a pair.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 93;
        },
    ),
    preset(
        "pair-at-most-95",
        "Pair at most 95",
        "Two-sided quotes that pay 95 cents at most for a pair.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 95;
        },
    ),
    preset(
        "pair-at-most-99",
        "Pair at most 99",
        "Two-sided quotes that pay 99 cents at most for a pair.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 99;
        },
    ),
    preset(
        "oracle-pair-at-most-95",
        "Oracle pair at most 95",
        "Pays 95 cents at most for a pair and cancels the losing side when the oracle moves.",
        |r| {
            base(r);
            r.cancel_on_oracle_move = true;
            r.max_excess = Some(15.0);
            r.pair_cap = 95;
        },
    ),
    preset(
        "excess-at-most-5",
        "Excess at most 5",
        "Stops buying a side that leads by more than 5 shares.",
        |r| {
            base(r);
            r.max_excess = Some(5.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "excess-at-most-8",
        "Excess at most 8",
        "Stops buying a side that leads by more than 8 shares.",
        |r| {
            base(r);
            r.max_excess = Some(8.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "excess-at-most-25",
        "Excess at most 25",
        "Stops buying a side that leads by more than 25 shares.",
        |r| {
            base(r);
            r.max_excess = Some(25.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "orders-of-2",
        "Orders of 2",
        "Two-sided quotes with orders of 2 shares.",
        |r| {
            base(r);
            r.order_shares = 2.0;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "orders-of-3",
        "Orders of 3",
        "Two-sided quotes with orders of 3 shares.",
        |r| {
            base(r);
            r.order_shares = 3.0;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "excess-lowers-price",
        "Excess lowers price",
        "Bids a side one cent lower for every 3 shares it leads by, up to 5 cents.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.skew = Skew::LowerPrice {
                per_shares: 3.0,
                most_cents: 5,
            };
        },
    ),
    preset(
        "excess-shrinks-orders",
        "Excess shrinks orders",
        "Shrinks the orders of the side that leads, to nothing at 10 shares of excess.",
        |r| {
            base(r);
            r.pair_cap = 97;
            r.skew = Skew::SmallerOrder {
                gone_at_shares: 10.0,
            };
        },
    ),
    preset(
        "lagging-side-1c-up",
        "Lagging side 1c up",
        "Bids one cent higher on the side that holds less.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.lagging_step_up = 1;
        },
    ),
    preset(
        "lagging-side-2c-up",
        "Lagging side 2c up",
        "Bids two cents higher on the side that holds less.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.lagging_step_up = 2;
        },
    ),
    preset(
        "lagging-side-pair-95",
        "Lagging side pair 95",
        "Bids one cent higher on the side that holds less and pays 95 cents at most for a pair.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 95;
            r.lagging_step_up = 1;
        },
    ),
    preset(
        "lagging-side-excess-8",
        "Lagging side excess 8",
        "Bids one cent higher on the side that holds less and allows 8 shares of excess.",
        |r| {
            base(r);
            r.max_excess = Some(8.0);
            r.pair_cap = 97;
            r.lagging_step_up = 1;
        },
    ),
    preset(
        "queue-at-most-20",
        "Queue at most 20",
        "Skips a best bid with more than 20 shares waiting.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.queue_max = Some(20.0);
        },
    ),
    preset(
        "queue-at-most-50",
        "Queue at most 50",
        "Skips a best bid with more than 50 shares waiting.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.queue_max = Some(50.0);
        },
    ),
    preset(
        "orders-of-10",
        "Orders of 10",
        "Two-sided quotes with orders of 10 shares.",
        |r| {
            base(r);
            r.order_shares = 10.0;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "orders-of-10-excess-30",
        "Orders of 10 excess 30",
        "Orders of 10 shares with up to 30 shares of excess.",
        |r| {
            base(r);
            r.order_shares = 10.0;
            r.max_excess = Some(30.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "orders-of-20-excess-30",
        "Orders of 20 excess 30",
        "Orders of 20 shares with up to 30 shares of excess.",
        |r| {
            base(r);
            r.order_shares = 20.0;
            r.max_excess = Some(30.0);
            r.pair_cap = 97;
        },
    ),
    preset(
        "cautious-after-losses",
        "Cautious after losses",
        "Bids lower after the price has moved against its latest purchases.",
        |r| {
            base(r);
            r.cancel_on_oracle_move = true;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.toxicity_weight = 3.0;
        },
    ),
];

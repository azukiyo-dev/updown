//! Several bids, a pace, a size or a direction.

use super::{preset, Preset};
use crate::strategy::variant::{Rules, SizeRule, Style};

fn base(r: &mut Rules) {
    r.every_ms = 1000;
    r.on_book_change = true;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "step-down-after-buys",
        "Step down after buys",
        "Bids one cent lower for each order it already holds on a side.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.step_down_per_order = true;
        },
    ),
    preset(
        "ladder-2",
        "Ladder 2",
        "Two bids on each side, one cent apart.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.levels = 2;
        },
    ),
    preset(
        "ladder-3",
        "Ladder 3",
        "Three bids on each side, one cent apart.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.levels = 3;
        },
    ),
    preset(
        "ladder-3-wide",
        "Ladder 3 wide",
        "Three bids on each side, two cents apart.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.levels = 3;
            r.level_gap = 2;
        },
    ),
    preset(
        "ladder-5",
        "Ladder 5",
        "Five bids on each side, one cent apart.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.levels = 5;
        },
    ),
    preset(
        "ladder-3-size-2",
        "Ladder 3 size 2",
        "Three bids of 2 shares on each side.",
        |r| {
            base(r);
            r.order_shares = 2.0;
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.levels = 3;
        },
    ),
    preset(
        "at-most-2-buys-a-minute",
        "At most 2 buys a minute",
        "Stops bidding after 2 purchases in a minute.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.most_buys_per_minute = Some(2);
        },
    ),
    preset(
        "at-most-4-buys-a-minute",
        "At most 4 buys a minute",
        "Stops bidding after 4 purchases in a minute.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.most_buys_per_minute = Some(4);
        },
    ),
    preset(
        "at-most-8-buys-a-minute",
        "At most 8 buys a minute",
        "Stops bidding after 8 purchases in a minute.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.most_buys_per_minute = Some(8);
        },
    ),
    preset(
        "average-up",
        "Average up",
        "Bids one cent higher for each order it already holds.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.step_up_per_order = true;
        },
    ),
    preset(
        "average-down-only",
        "Average down only",
        "Never bids over the average price it paid.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.most_above_average = Some(0);
        },
    ),
    preset(
        "at-most-2c-above-cost",
        "At most 2c above cost",
        "Never bids more than 2 cents over its average price.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.most_above_average = Some(2);
        },
    ),
    preset(
        "average-up-only",
        "Average up only",
        "Never bids more than 2 cents under its average price.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.most_below_average = Some(2);
        },
    ),
    preset(
        "growing-orders",
        "Growing orders",
        "Larger orders as it holds more, as a comparison.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.size_rule = SizeRule::Growing;
        },
    ),
    preset(
        "shrinking-orders",
        "Shrinking orders",
        "Smaller orders as it holds more.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.size_rule = SizeRule::Shrinking;
        },
    ),
    preset(
        "outsider-average-down",
        "Outsider average down",
        "Buys the cheap side lower and lower, as a comparison.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.price_ceiling = 35;
            r.step_down_per_order = true;
        },
    ),
    preset(
        "ladder-3-lagging-up",
        "Ladder 3 lagging up",
        "Three bids a side, one cent higher on the side that holds less.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.lagging_step_up = 1;
            r.levels = 3;
        },
    ),
    preset(
        "ladder-2-at-most-65",
        "Ladder 2 at most 65",
        "Two bids a side, none over 65 cents.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.price_ceiling = 65;
            r.levels = 2;
        },
    ),
    preset(
        "4-buys-a-minute-at-most-65",
        "4 buys a minute at most 65",
        "At most 4 purchases a minute and no bid over 65 cents.",
        |r| {
            base(r);
            r.max_excess = Some(15.0);
            r.pair_cap = 97;
            r.price_ceiling = 65;
            r.most_buys_per_minute = Some(4);
        },
    ),
    preset(
        "favorite-ladder-3",
        "Favorite ladder 3",
        "Three bids under the best bid of the favorite side.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.levels = 3;
        },
    ),
    preset(
        "favorite-4-buys-a-minute",
        "Favorite 4 buys a minute",
        "Builds the favorite side with 4 purchases a minute at most.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.most_buys_per_minute = Some(4);
        },
    ),
    preset(
        "favorite-average-up",
        "Favorite average up",
        "Builds the favorite side bidding higher each time.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.step_up_per_order = true;
        },
    ),
    preset(
        "favorite-average-up-only",
        "Favorite average up only",
        "Builds the favorite side without bidding under its average price less 2 cents.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.most_below_average = Some(2);
        },
    ),
    preset(
        "favorite-average-down-only",
        "Favorite average down only",
        "Builds the favorite side without bidding over its average price.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.most_above_average = Some(0);
        },
    ),
    preset(
        "favorite-shrinking-orders",
        "Favorite shrinking orders",
        "Builds the favorite side with smaller and smaller orders.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.size_rule = SizeRule::Shrinking;
        },
    ),
    preset(
        "favorite-growing-orders",
        "Favorite growing orders",
        "Builds the favorite side with larger and larger orders, as a comparison.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.size_rule = SizeRule::Growing;
        },
    ),
    preset(
        "favorite-ladder-3-4-a-minute",
        "Favorite ladder 3 4 a minute",
        "Three bids on the favorite side and 4 purchases a minute at most.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.max_excess = Some(30.0);
            r.favorite_cents = 55;
            r.favorite_by_model = true;
            r.levels = 3;
            r.most_buys_per_minute = Some(4);
        },
    ),
    preset(
        "favorite-65-ladder-stop-60",
        "Favorite 65 ladder stop 60",
        "Three bids on a side at 65 cents or more, stopping 60 seconds before the end.",
        |r| {
            base(r);
            r.style = Style::Favorite;
            r.stop_seconds = 60;
            r.max_excess = Some(30.0);
            r.favorite_cents = 65;
            r.favorite_by_model = true;
            r.levels = 3;
        },
    ),
];

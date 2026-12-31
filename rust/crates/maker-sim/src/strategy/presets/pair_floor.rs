//! Least prices, sale pace and dumping for pair sellers.

use super::{preset, Preset};
use crate::strategy::variant::{BelowFloor, PairFloor, Reference, Rules, SellSides, Style};

fn base(r: &mut Rules) {
    r.style = Style::PairSeller;
}

pub const PRESETS: &[Preset] = &[
    preset(
        "pair-floor-100",
        "Pair floor 100",
        "Sells a side only if the pair comes to 1.00 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 0,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-101",
        "Pair floor 101",
        "Sells a side only if the pair comes to 1.01 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 1,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-102",
        "Pair floor 102",
        "Sells a side only if the pair comes to 1.02 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-103",
        "Pair floor 103",
        "Sells a side only if the pair comes to 1.03 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 3,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-104",
        "Pair floor 104",
        "Sells a side only if the pair comes to 1.04 dollars or more.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 4,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-102-from-other-ask",
        "Pair floor 102 from other ask",
        "Pair floor of 1.02 that starts from the best ask of the other side.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::OtherAsk,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-102-second-leg",
        "Pair floor 102 second leg",
        "Pair floor of 1.02 that only checks the second side sold.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Free,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-102-raise",
        "Pair floor 102 raise",
        "Raises the ask to the 1.02 pair floor instead of skipping.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Raise,
            });
        },
    ),
    preset(
        "pair-floor-104-raise",
        "Pair floor 104 raise",
        "Raises the ask to the 1.04 pair floor instead of skipping.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 4,
                reference: Reference::Half,
                below: BelowFloor::Raise,
            });
        },
    ),
    preset(
        "pair-floor-102-reversed",
        "Pair floor 102 reversed",
        "Sells only under the 1.02 pair floor, as a comparison.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::OnlySell,
            });
        },
    ),
    preset(
        "pair-floor-spread-2",
        "Pair floor spread 2",
        "Pair floor of 1.02 on books with a spread of 2 cents.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_min_spread = 2;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-1c-over",
        "Pair floor 1c over",
        "Pair floor of 1.02 with asks one cent over the best ask.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.ask_offset_cents = 1;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-orders-of-2",
        "Pair floor orders of 2",
        "Pair floor of 1.02 with orders of 2 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 2.0;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-orders-of-20",
        "Pair floor orders of 20",
        "Pair floor of 1.02 with orders of 20 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 20.0;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-never-move",
        "Pair floor never move",
        "Pair floor of 1.02 with asks that never move.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.keep_within_cents = 98;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-every-2s",
        "Pair floor every 2s",
        "Pair floor of 1.02 with asks moved every 2 seconds.",
        |r| {
            base(r);
            r.every_ms = 2000;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-from-180s",
        "Pair floor from 180s",
        "Pair floor of 1.02 in the last 180 seconds only.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.start_seconds = Some(180);
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-price-2s-old",
        "Pair floor price 2s old",
        "Pair floor of 1.02 that joins only a best price 2 seconds old.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.price_age_ms = 2000;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-split-150",
        "Pair floor split 150",
        "Pair floor of 1.02 on 150 pairs.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 150.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-binance-cancel",
        "Pair floor Binance cancel",
        "Pair floor of 1.02 that cancels on Binance moves.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.binance_cancel_bps = 5.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pairs-20-a-minute",
        "Pairs 20 a minute",
        "Sells 20 shares a minute and a side at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.shares_per_minute = Some(20.0);
        },
    ),
    preset(
        "pairs-40-a-minute",
        "Pairs 40 a minute",
        "Sells 40 shares a minute and a side at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.shares_per_minute = Some(40.0);
        },
    ),
    preset(
        "pairs-40-a-minute-late-up",
        "Pairs 40 a minute late up",
        "40 shares a minute, 2 cents dearer in the last 30 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.late_seconds = 30;
            r.late_ask_offset = 2;
            r.shares_per_minute = Some(40.0);
        },
    ),
    preset(
        "pairs-40-a-minute-stop-60",
        "Pairs 40 a minute stop 60",
        "40 shares a minute, stopping 60 seconds before the end.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.stop_seconds = 60;
            r.split_pairs = 100.0;
            r.shares_per_minute = Some(40.0);
        },
    ),
    preset(
        "pair-floor-25-a-minute",
        "Pair floor 25 a minute",
        "25 shares a minute with the 1.02 pair floor.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
            r.shares_per_minute = Some(25.0);
        },
    ),
    preset(
        "dump-excess-under-30",
        "Dump excess under 30",
        "Sells the unpaired shares at once when the model gives them under 30 cents.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.dump_under_cents = 30;
            r.dump_by_taking = true;
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "dump-excess-under-40",
        "Dump excess under 40",
        "Sells the unpaired shares at once when the model gives them under 40 cents.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.dump_under_cents = 40;
            r.dump_by_taking = true;
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "dump-excess-under-40-last-60s",
        "Dump excess under 40 last 60s",
        "Dumps the unpaired shares under 40 cents only in the last 60 seconds.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.dump_under_cents = 40;
            r.dump_by_taking = true;
            r.dump_last_seconds = Some(60);
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "dump-excess-pair-floor",
        "Dump excess pair floor",
        "Dumps the unpaired shares under 40 cents and keeps the 1.02 pair floor.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.dump_under_cents = 40;
            r.dump_by_taking = true;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "dump-excess-reversed",
        "Dump excess reversed",
        "Dumps the unpaired shares of the favorite, as a comparison.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.dump_under_cents = 40;
            r.dump_reversed = true;
            r.dump_by_taking = true;
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pairs-model-plus-2",
        "Pairs model plus 2",
        "Asks at least the model price plus 2 cents.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_margin = 2;
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pairs-model-plus-3",
        "Pairs model plus 3",
        "Asks at least the model price plus 3 cents.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_margin = 3;
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pairs-model-plus-5",
        "Pairs model plus 5",
        "Asks at least the model price plus 5 cents.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_margin = 5;
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pair-floor-model-plus-3",
        "Pair floor model plus 3",
        "Model price plus 3 cents together with the 1.02 pair floor.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_margin = 3;
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pair-floor-excess-3",
        "Pair floor excess 3",
        "Pair floor of 1.02 and stops a side sold 3 shares ahead.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(3.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-excess-5",
        "Pair floor excess 5",
        "Pair floor of 1.02 and stops a side sold 5 shares ahead.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-excess-10",
        "Pair floor excess 10",
        "Pair floor of 1.02 and stops a side sold 10 shares ahead.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(10.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-excess-20",
        "Pair floor excess 20",
        "Pair floor of 1.02 and stops a side sold 20 shares ahead.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(20.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-100-excess-5",
        "Pair floor 100 excess 5",
        "Pair floor of 1.00 with 5 shares of excess at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 0,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-104-excess-5",
        "Pair floor 104 excess 5",
        "Pair floor of 1.04 with 5 shares of excess at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 4,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-model-excess-5",
        "Pair floor model excess 5",
        "Model floor, pair floor and 5 shares of excess at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_margin = 3;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pair-floor-model-excess-10",
        "Pair floor model excess 10",
        "Model floor, pair floor and 10 shares of excess at most.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_margin = 3;
            r.sold_excess_stop = Some(10.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pair-floor-excess-5-price",
        "Pair floor excess 5 price",
        "Pair floor, 5 shares of excess at most and a dearer ask on the side ahead.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
            r.sold_excess_per_cent = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-excess-5-orders-of-2",
        "Pair floor excess 5 orders of 2",
        "Pair floor, 5 shares of excess at most and orders of 2 shares.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.order_shares = 2.0;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pair-floor-excess-5-dump",
        "Pair floor excess 5 dump",
        "Pair floor, 5 shares of excess at most and dumps a lost excess.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.dump_under_cents = 40;
            r.dump_by_taking = true;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
            r.model_before_last_minute = true;
        },
    ),
    preset(
        "pair-floor-excess-5-split-400",
        "Pair floor excess 5 split 400",
        "Pair floor and 5 shares of excess at most on 400 pairs.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 400.0;
            r.sold_excess_stop = Some(5.0);
            r.pair_floor = Some(PairFloor {
                cents_over_dollar: 2,
                reference: Reference::Half,
                below: BelowFloor::Skip,
            });
        },
    ),
    preset(
        "pairs-excess-stop-5-control",
        "Pairs excess stop 5 control",
        "Excess of 5 shares at most with no pair floor, as a comparison.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.sold_excess_stop = Some(5.0);
        },
    ),
    preset(
        "pairs-sell-favorite-only",
        "Pairs sell favorite only",
        "Sells only the side the model favors.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_before_last_minute = true;
            r.sell_sides = SellSides::Favorite;
        },
    ),
    preset(
        "pairs-sell-outsider-only",
        "Pairs sell outsider only",
        "Sells only the side the model does not favor, as a comparison.",
        |r| {
            base(r);
            r.every_ms = 500;
            r.split_pairs = 100.0;
            r.model_before_last_minute = true;
            r.sell_sides = SellSides::Outsider;
        },
    ),
];

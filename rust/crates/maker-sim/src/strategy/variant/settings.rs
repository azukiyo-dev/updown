//! The settings shown for a variant: the order size, and every rule that differs from the
//! plain one.

use serde_json::{json, Value};

use super::{
    Anchor, BelowFloor, Exposure, Reference, Rules, SellAs, SellSides, SizeRule, Skew, Style,
};

pub fn list(rules: &Rules) -> Vec<(&'static str, Value)> {
    let plain = Rules::default();
    let mut list = vec![("order shares", json!(rules.order_shares))];
    // Each line: the name shown, then the rule as a value.
    macro_rules! differing {
        ($($name:literal: $field:ident => $value:expr,)*) => {$(
            if rules.$field != plain.$field {
                list.push(($name, $value));
            }
        )*};
    }
    differing! {
        "style": style => json!(match rules.style {
            Style::TwoSided => "both sides",
            Style::Favorite => "favorite only",
            Style::Outsider => "outsider only",
            Style::Inventory => "leaning away from what it holds",
            Style::PairSeller => "selling split pairs",
        }),
        "milliseconds between quotes": every_ms => json!(rules.every_ms),
        "quotes at every book change": on_book_change => json!(rules.on_book_change),
        "quotes when the middle price moves": on_price_move => json!(rules.on_price_move),
        "stops with this many seconds left": stop_seconds => json!(rules.stop_seconds),
        "starts with this many seconds left": start_seconds => json!(rules.start_seconds),
        "pairs split at the start": split_pairs => json!(rules.split_pairs),
        "cancels on oracle moves": cancel_on_oracle_move => json!(rules.cancel_on_oracle_move),
        "cents an order may be off and stay": keep_within_cents => json!(rules.keep_within_cents),
        "milliseconds a change must last": change_after_ms => json!(rules.change_after_ms),
        "Binance move that cancels, in basis points": binance_cancel_bps
            => json!(rules.binance_cancel_bps),
        "milliseconds off after a Binance move": binance_block_ms
            => json!(rules.binance_block_ms),
        "cancels the other side on Binance moves": binance_cancel_reversed
            => json!(rules.binance_cancel_reversed),
        "seconds a Binance move is measured over": binance_window_seconds
            => json!(rules.binance_window_seconds),
        "model reads Binance ahead of the oracle": binance_spot => json!(rules.binance_spot),
        "Binance move that is followed, in basis points": lead_bps => json!(rules.lead_bps),
        "cents higher on the followed side": lead_step_up => json!(rules.lead_step_up),
        "follows the other side": lead_reversed => json!(rules.lead_reversed),
        "quiet under this Binance move, in basis points": calm_bps => json!(rules.calm_bps),
        "price taken from": anchor => json!(match rules.anchor {
            Anchor::BestBid => "the best bid",
            Anchor::WeightedMiddle => "the weighted middle",
            Anchor::OracleSteps => "oracle steps",
            Anchor::Model => "the price model",
        }),
        "cents added to the price": offset_cents => json!(rules.offset_cents),
        "smallest spread in cents": min_spread => json!(rules.min_spread),
        "most unpaired shares": max_excess => json!(rules.max_excess),
        "most paid for a pair in cents": pair_cap => json!(rules.pair_cap),
        "excess": skew => json!(match rules.skew {
            Skew::None => "no effect".to_string(),
            Skew::LowerPrice { per_shares, most_cents } => format!(
                "a cent lower for every {per_shares} shares, {most_cents} at most"
            ),
            Skew::SmallerOrder { gone_at_shares } => {
                format!("smaller orders, none at {gone_at_shares} shares")
            }
        }),
        "cents lower for each cent lost after a trade": toxicity_weight
            => json!(rules.toxicity_weight),
        "least gap between model and book in cents": model_gap_cents
            => json!(rules.model_gap_cents),
        "oracle move worth a cent": oracle_step => json!(rules.oracle_step),
        "least price of a favorite in cents": favorite_cents => json!(rules.favorite_cents),
        "favorite named by the model": favorite_by_model => json!(rules.favorite_by_model),
        "favorite only with this many seconds left": favorite_from_seconds
            => json!(rules.favorite_from_seconds),
        "cents lower on the losing side": losing_side_step_back
            => json!(rules.losing_side_step_back),
        "half size on the losing side": losing_side_half_size
            => json!(rules.losing_side_half_size),
        "cents added late": late_offset_cents => json!(rules.late_offset_cents),
        "late means this many seconds left": late_seconds => json!(rules.late_seconds),
        "cents higher on the lagging side": lagging_step_up => json!(rules.lagging_step_up),
        "lowest bid in cents": price_floor => json!(rules.price_floor),
        "highest bid in cents": price_ceiling => json!(rules.price_ceiling),
        "highest late bid in cents": late_price_ceiling => json!(rules.late_price_ceiling),
        "learning": learning => json!(rules.learning.map(|l| format!(
            "{} results, {} cents a share{}",
            l.results,
            l.least_cents,
            if l.reversed { ", reversed" } else { "" }
        ))),
        "bids on each side": levels => json!(rules.levels),
        "cents between them": level_gap => json!(rules.level_gap),
        "most purchases a minute": most_buys_per_minute => json!(rules.most_buys_per_minute),
        "a cent higher for each order held": step_up_per_order
            => json!(rules.step_up_per_order),
        "a cent lower for each order held": step_down_per_order
            => json!(rules.step_down_per_order),
        "order size": size_rule => json!(match rules.size_rule {
            SizeRule::Same => "the same",
            SizeRule::Growing => "growing",
            SizeRule::Shrinking => "shrinking",
        }),
        "most cents over the average cost": most_above_average
            => json!(rules.most_above_average),
        "most cents under the average cost": most_below_average
            => json!(rules.most_below_average),
        "longest queue joined": queue_max => json!(rules.queue_max),
        "youngest price joined, in milliseconds": price_age_ms => json!(rules.price_age_ms),
        "sells what it holds": sells => json!(rules.sells),
        "sale margin in cents": sale_margin => json!(rules.sale_margin),
        "sells at the model price": sells_at_model => json!(rules.sells_at_model),
        "risk aversion": risk_aversion => json!(rules.risk_aversion),
        "fill rate": fill_rate => json!(rules.fill_rate),
        "excess weighed by": exposure => json!(match rules.exposure {
            Exposure::Shares => "shares",
            Exposure::Uncertainty => "uncertainty",
        }),
        "wider spread on the heavy side": wider_on_excess => json!(rules.wider_on_excess),
        "lean": lean => json!(rules.lean.map(|l| format!(
            "silent over {} orders, {} cents closer for each one on the other side",
            l.silent_over_orders, l.closer_cents
        ))),
        "sells an excess over this many orders": exit_excess_orders
            => json!(rules.exit_excess_orders),
        "in the last seconds": exit_last_seconds => json!(rules.exit_last_seconds),
        "most cents lost on that sale": exit_loss_cents => json!(rules.exit_loss_cents),
        "cents added to the ask": ask_offset_cents => json!(rules.ask_offset_cents),
        "least sum of both asks, cents over a dollar": ask_sum_over_dollar
            => json!(rules.ask_sum_over_dollar),
        "cents added to late asks": late_ask_offset => json!(rules.late_ask_offset),
        "asks over the model by cents": model_margin => json!(rules.model_margin),
        "dumps a side under this model price": dump_under_cents
            => json!(rules.dump_under_cents),
        "dumps the favorite instead": dump_reversed => json!(rules.dump_reversed),
        "dumps by taking the bids": dump_by_taking => json!(rules.dump_by_taking),
        "dumps in the last seconds": dump_last_seconds => json!(rules.dump_last_seconds),
        "stops a side sold ahead by shares": sold_excess_stop
            => json!(rules.sold_excess_stop),
        "a cent more for every shares sold ahead": sold_excess_per_cent
            => json!(rules.sold_excess_per_cent),
        "longest queue joined by an ask": ask_queue_max => json!(rules.ask_queue_max),
        "smallest spread to ask": ask_min_spread => json!(rules.ask_min_spread),
        "pair floor": pair_floor => json!(rules.pair_floor.map(|f| {
            let start = match f.reference {
                Reference::Half => "half",
                Reference::OtherAsk => "the other ask",
                Reference::Free => "nothing",
            };
            let below = match f.below {
                BelowFloor::Skip => "stays out under it",
                BelowFloor::Raise => "asks the floor",
                BelowFloor::OnlySell => "sells only under it",
            };
            format!(
                "{} cents for a pair, first side from {start}, {below}",
                100 + f.cents_over_dollar
            )
        })),
        "shares sold a minute on each side": shares_per_minute
            => json!(rules.shares_per_minute),
        "model prices before the last minute": model_before_last_minute
            => json!(rules.model_before_last_minute),
        "sides sold": sell_sides => json!(match rules.sell_sides {
            SellSides::Both => "both",
            SellSides::Favorite => "favorite",
            SellSides::Outsider => "outsider",
        }),
        "asks laid out as": sell_as => json!(match rules.sell_as {
            SellAs::OneOrder => "one order",
            SellAs::All => "everything at once",
            SellAs::Ladder => "a ladder",
        }),
    }
    list
}

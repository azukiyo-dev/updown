//! Every setting a variant can have. A preset starts from the default and changes a few.

use updown_core::rules::MIN_ORDER_SHARES;

/// What a variant does.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Style {
    /// A bid on each side.
    #[default]
    TwoSided,
    /// Bids only on the side that is likely to win.
    Favorite,
    /// Bids only on the side that is likely to lose.
    Outsider,
    /// Bids around a price that leans away from the side it already holds.
    Inventory,
    /// Splits dollars into pairs and sells both sides.
    PairSeller,
}

/// Where the price of a bid comes from.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Anchor {
    #[default]
    BestBid,
    /// One cent under the middle price weighted by the size on each side.
    WeightedMiddle,
    /// One cent under a price that moves one cent each time the oracle moves a fixed step.
    OracleSteps,
    /// One cent under the price model, once the last minute has begun.
    Model,
}

/// What holding more of one side than of the other does to its bids.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Skew {
    #[default]
    None,
    /// One cent lower for every `per_shares` of excess, `most_cents` at most.
    LowerPrice { per_shares: f64, most_cents: i64 },
    /// The order shrinks, to nothing at this excess.
    SmallerOrder { gone_at_shares: f64 },
}

/// How the size of a bid follows what is already held.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum SizeRule {
    #[default]
    Same,
    /// Half as large again for each order held, three times at most.
    Growing,
    Shrinking,
}

/// How the asks of a pair seller are laid out.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum SellAs {
    #[default]
    OneOrder,
    /// Everything held in one ask.
    All,
    /// One order at each price going up.
    Ladder,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum SellSides {
    #[default]
    Both,
    Favorite,
    Outsider,
}

/// What the first side is compared with while the other side has not sold anything.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Reference {
    /// Half of the price of the pair.
    Half,
    /// The best ask of the other side.
    OtherAsk,
    /// Nothing: only the second side is checked.
    Free,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum BelowFloor {
    Skip,
    /// Ask the floor price instead.
    Raise,
    /// Sell only under the floor, to show what the floor is worth.
    OnlySell,
}

/// The least a pair of one Up and one Down share may be sold for.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PairFloor {
    pub cents_over_dollar: i64,
    pub reference: Reference,
    pub below: BelowFloor,
}

/// Bids only where buying has paid so far.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Learning {
    /// A zone is tried until it has this many results.
    pub results: u32,
    /// What a share must have been worth over its price, in cents.
    pub least_cents: i64,
    /// Bids only in the zones that lost, to show what learning is worth.
    pub reversed: bool,
}

/// How the price of an excess is measured by the inventory style.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Exposure {
    #[default]
    Shares,
    /// Excess shares weighted by how uncertain the side still is.
    Uncertainty,
}

/// Leans harder against an excess than the model alone does.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Lean {
    /// Stops bidding a side whose excess is over this many orders.
    pub silent_over_orders: f64,
    /// Cents the other side moves up for each order of excess.
    pub closer_cents: f64,
}

/// Times are in seconds before the end of the market, prices in cents.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rules {
    pub style: Style,

    pub every_ms: i64,
    pub on_book_change: bool,
    /// Quotes again when the weighted middle price moves by a cent.
    pub on_price_move: bool,
    pub stop_seconds: i64,
    /// Nothing is quoted before this time. `None`: from the start of the market.
    pub start_seconds: Option<i64>,
    pub order_shares: f64,
    pub split_pairs: f64,
    pub cancel_on_oracle_move: bool,
    /// An order at most this many cents from the wanted price keeps its place.
    pub keep_within_cents: i64,
    /// A change of price must be wanted this long before it is made.
    pub change_after_ms: i64,

    pub binance_cancel_bps: f64,
    pub binance_block_ms: i64,
    /// Cancels the wrong side on a Binance move, to show what cancelling is worth.
    pub binance_cancel_reversed: bool,
    pub binance_window_seconds: i64,
    /// Adds the Binance price to the price model, before the oracle shows it.
    pub binance_spot: bool,
    /// Bids only the side Binance favors when it moves this much.
    pub lead_bps: f64,
    pub lead_step_up: i64,
    pub lead_reversed: bool,
    /// No bid while Binance moves this much.
    pub calm_bps: f64,

    pub anchor: Anchor,
    pub offset_cents: i64,
    pub min_spread: i64,
    /// Stops buying a side that leads the other by more than this many shares.
    pub max_excess: Option<f64>,
    /// Most paid for a pair when completing it. 100 turns the rule off.
    pub pair_cap: i64,
    pub skew: Skew,
    /// Cents lower for each cent the price moved against recent purchases.
    pub toxicity_weight: f64,
    /// Trades only when the model and the book differ by this much.
    pub model_gap_cents: i64,
    /// Oracle move that counts as one cent.
    pub oracle_step: f64,
    /// Least chance, in cents, for a side to be the favorite.
    pub favorite_cents: i64,
    pub favorite_by_model: bool,
    /// From this time on, only the favorite side is bid.
    pub favorite_from_seconds: Option<i64>,
    /// Cents lower on the side the model says will lose.
    pub losing_side_step_back: i64,
    pub losing_side_half_size: bool,
    /// Added to the price once `late_seconds` are left.
    pub late_offset_cents: i64,
    pub late_seconds: i64,
    /// Cents higher on the side that holds less than the other.
    pub lagging_step_up: i64,
    pub price_floor: i64,
    pub price_ceiling: i64,
    pub late_price_ceiling: Option<i64>,
    pub learning: Option<Learning>,
    /// Bids on each side, one under the other.
    pub levels: u32,
    pub level_gap: i64,
    pub most_buys_per_minute: Option<u32>,
    /// One cent higher for each order already held.
    pub step_up_per_order: bool,
    /// One cent lower for each order already held.
    pub step_down_per_order: bool,
    pub size_rule: SizeRule,
    pub most_above_average: Option<i64>,
    pub most_below_average: Option<i64>,
    /// Does not join a best bid with more shares than this waiting.
    pub queue_max: Option<f64>,
    /// Does not join a best price that is younger than this.
    pub price_age_ms: i64,

    /// Also offers for sale what it holds.
    pub sells: bool,
    pub sale_margin: i64,
    /// Asks the model price plus the margin, not the average cost plus the margin.
    pub sells_at_model: bool,

    pub risk_aversion: f64,
    pub fill_rate: f64,
    pub exposure: Exposure,
    /// The spread widens on the side that has an excess.
    pub wider_on_excess: bool,
    pub lean: Option<Lean>,

    /// Sells an excess of more than this many orders to the buyers at once. 0 means never.
    pub exit_excess_orders: f64,
    pub exit_last_seconds: i64,
    pub exit_loss_cents: i64,

    pub ask_offset_cents: i64,
    /// Least price of both asks together, in cents over a dollar.
    pub ask_sum_over_dollar: i64,
    pub late_ask_offset: i64,
    /// Asks at least the model price plus this. 0 turns the rule off.
    pub model_margin: i64,
    /// Sells cheap a side whose model price is under this. 0 turns the rule off.
    pub dump_under_cents: i64,
    /// Sells the likely winner instead, to show what dumping is worth.
    pub dump_reversed: bool,
    /// Dumps by taking the bids at once.
    pub dump_by_taking: bool,
    pub dump_last_seconds: Option<i64>,
    /// Stops selling a side sold this many shares more than the other.
    pub sold_excess_stop: Option<f64>,
    /// Asks one cent more for every this many shares sold in excess.
    pub sold_excess_per_cent: Option<f64>,
    pub ask_queue_max: Option<f64>,
    pub ask_min_spread: i64,
    pub pair_floor: Option<PairFloor>,
    pub shares_per_minute: Option<f64>,
    /// The model also prices before the last minute, from the last oracle price.
    pub model_before_last_minute: bool,
    pub sell_sides: SellSides,
    pub sell_as: SellAs,
}

impl Default for Rules {
    fn default() -> Self {
        Rules {
            style: Style::TwoSided,
            every_ms: 250,
            on_book_change: false,
            on_price_move: false,
            stop_seconds: 12,
            start_seconds: None,
            order_shares: MIN_ORDER_SHARES,
            split_pairs: 0.0,
            cancel_on_oracle_move: false,
            keep_within_cents: 0,
            change_after_ms: 0,
            binance_cancel_bps: 0.0,
            binance_block_ms: 1500,
            binance_cancel_reversed: false,
            binance_window_seconds: 2,
            binance_spot: false,
            lead_bps: 0.0,
            lead_step_up: 0,
            lead_reversed: false,
            calm_bps: 0.0,
            anchor: Anchor::BestBid,
            offset_cents: 0,
            min_spread: 2,
            max_excess: None,
            pair_cap: 100,
            skew: Skew::None,
            toxicity_weight: 0.0,
            model_gap_cents: 0,
            oracle_step: 5.0,
            favorite_cents: 60,
            favorite_by_model: false,
            favorite_from_seconds: None,
            losing_side_step_back: 0,
            losing_side_half_size: false,
            late_offset_cents: 0,
            late_seconds: 90,
            lagging_step_up: 0,
            price_floor: 0,
            price_ceiling: 100,
            late_price_ceiling: None,
            learning: None,
            levels: 1,
            level_gap: 1,
            most_buys_per_minute: None,
            step_up_per_order: false,
            step_down_per_order: false,
            size_rule: SizeRule::Same,
            most_above_average: None,
            most_below_average: None,
            queue_max: None,
            price_age_ms: 0,
            sells: false,
            sale_margin: 2,
            sells_at_model: false,
            risk_aversion: 0.1,
            fill_rate: 1.5,
            exposure: Exposure::Shares,
            wider_on_excess: false,
            lean: None,
            exit_excess_orders: 0.0,
            exit_last_seconds: 0,
            exit_loss_cents: 0,
            ask_offset_cents: 0,
            ask_sum_over_dollar: 0,
            late_ask_offset: 0,
            model_margin: 0,
            dump_under_cents: 0,
            dump_reversed: false,
            dump_by_taking: false,
            dump_last_seconds: None,
            sold_excess_stop: None,
            sold_excess_per_cent: None,
            ask_queue_max: None,
            ask_min_spread: 0,
            pair_floor: None,
            shares_per_minute: None,
            model_before_last_minute: false,
            sell_sides: SellSides::Both,
            sell_as: SellAs::OneOrder,
        }
    }
}

//! The strategies, each a set of settings of the same quoting program.

/// Shares of one order, unless `--size` says otherwise. The exchange takes no less.
pub const SIZE: f64 = 5.0;
/// Every order is cancelled and nothing is quoted this many seconds before the end.
pub const STOP_S: i64 = 12;
/// How long a bid stays away after the oracle moved against its side.
pub const ORACLE_COOLDOWN_MS: i64 = 500;
/// The Binance move that gives a lead is measured over this long.
pub const BINANCE_WINDOW_MS: i64 = 2_000;
/// An ask is this many cents over the average price paid, at least.
pub const SELL_MARGIN: i64 = 2;
/// In the last seconds, a side priced under `LIQUIDATE_UNDER` cents is sold just over
/// the best bid, whatever it cost.
pub const LIQUIDATE_S: i64 = 90;
pub const LIQUIDATE_UNDER: i64 = 40;
/// Pairs are merged back into dollars once there are this many.
pub const MERGE_PAIRS: f64 = 5.0;
/// Inventory aversion and order arrival of Avellaneda and Stoikov.
pub const GAMMA: f64 = 0.10;
pub const KAPPA: f64 = 1.5;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Preset {
    pub id: &'static str,
    pub name: &'static str,
    pub about: &'static str,
    /// Cents over the best bid.
    pub offset: i64,
    /// Smallest gap between best bid and best ask, in cents, for a side to be quoted.
    pub min_spread: i64,
    /// No more bids on a side that is this many shares ahead of the other. 0: no limit.
    pub skew: f64,
    /// Most paid for one Up plus one Down share, in cents. 100: no limit.
    pub pair_max: i64,
    /// Quotes again when the book changes, not only on the clock.
    pub on_book_change: bool,
    /// Removes the bid on the side an oracle move hurts.
    pub oracle_cancel: bool,
    /// Time between two quotes on the clock, in milliseconds.
    pub every_ms: i64,
    /// Prices come from the inventory and the volatility, not from the best bid.
    pub avellaneda: bool,
    /// Bids one cent under the fair price of the oracle in the last minute, and under the
    /// middle of the book before.
    pub oracle_anchor: bool,
    /// On a book change, quotes only if the price weighted by sizes moved a cent.
    pub only_on_micro_move: bool,
    /// Bids one cent lower for each order already bought on that side.
    pub refill_step: bool,
    /// A Binance move of this many basis points leaves only the favored side. 0: off.
    pub binance_lead_bps: f64,
    pub sell: bool,
    pub merge: bool,
    /// Dollars split into pairs when a market opens.
    pub split: f64,
}

const BASE: Preset = Preset {
    id: "",
    name: "",
    about: "",
    offset: 0,
    min_spread: 2,
    skew: 15.0,
    pair_max: 97,
    on_book_change: true,
    oracle_cancel: false,
    every_ms: 1_000,
    avellaneda: false,
    oracle_anchor: false,
    only_on_micro_move: false,
    refill_step: false,
    binance_lead_bps: 0.0,
    sell: false,
    merge: false,
    split: 0.0,
};

const DUO: Preset = Preset {
    oracle_cancel: true,
    sell: true,
    merge: true,
    ..BASE
};

pub const PRESETS: [Preset; 16] = [
    Preset {
        id: "spread-3",
        name: "Wide spreads only",
        about: "Bids at the best bid on Up and Down when the spread is 3 cents or more.",
        min_spread: 3,
        skew: 0.0,
        oracle_cancel: true,
        ..BASE
    },
    Preset {
        id: "penny-in",
        name: "One cent ahead",
        about: "Bids one cent over the best bid when the spread is 3 cents or more, every \
                250 ms.",
        offset: 1,
        min_spread: 3,
        skew: 0.0,
        on_book_change: false,
        oracle_cancel: true,
        every_ms: 250,
        ..BASE
    },
    Preset {
        id: "skew",
        name: "Two sided, balanced",
        about: "Bids at the best bid and stops buying a side that is 15 shares ahead.",
        oracle_cancel: true,
        ..BASE
    },
    Preset {
        id: "two-sided",
        name: "Two sided",
        about: "Bids at the best bid on Up and Down, however unbalanced.",
        skew: 0.0,
        oracle_cancel: true,
        ..BASE
    },
    Preset {
        id: "avellaneda",
        name: "Avellaneda and Stoikov",
        about: "Bids lean away from the inventory and widen with the volatility.",
        min_spread: 0,
        skew: 0.0,
        pair_max: 100,
        avellaneda: true,
        ..BASE
    },
    Preset {
        id: "harvest",
        name: "Buy pairs and merge",
        about: "Balanced bids, and pairs merged back into dollars.",
        oracle_cancel: true,
        merge: true,
        ..BASE
    },
    Preset {
        id: "harvest-avellaneda",
        name: "Avellaneda and merge",
        about: "Avellaneda and Stoikov bids, 10 shares ahead at most, pairs merged.",
        min_spread: 0,
        skew: 10.0,
        avellaneda: true,
        merge: true,
        ..BASE
    },
    Preset {
        id: "duo",
        name: "Bids and asks",
        about: "Balanced bids, asks on what is held, and pairs merged.",
        ..DUO
    },
    Preset {
        id: "mix",
        name: "Split, bids and asks",
        about: "Like duo, after splitting 20 dollars into pairs when a market opens.",
        split: 20.0,
        ..DUO
    },
    Preset {
        id: "anchor-slow",
        name: "Fair price, patient",
        about: "Bids under the fair price of the oracle, when the book price moves.",
        on_book_change: false,
        oracle_anchor: true,
        only_on_micro_move: true,
        ..BASE
    },
    Preset {
        id: "anchor",
        name: "Fair price",
        about: "Bids under the fair price of the oracle at every book change.",
        oracle_anchor: true,
        ..BASE
    },
    Preset {
        id: "skew-patient",
        name: "Balanced, patient",
        about: "Balanced bids, quoted again when the price weighted by sizes moves.",
        on_book_change: false,
        only_on_micro_move: true,
        ..BASE
    },
    Preset {
        id: "skew-no-oracle",
        name: "Balanced, no oracle",
        about: "Balanced bids at every book change, deaf to the oracle.",
        ..BASE
    },
    Preset {
        id: "step-in",
        name: "Step in",
        about: "Balanced bids one cent over the best bid when the spread allows.",
        offset: 1,
        ..BASE
    },
    Preset {
        id: "step-in-lead",
        name: "Step in, follow Binance",
        about: "Like step-in, but a sharp Binance move leaves only the favored side.",
        offset: 1,
        binance_lead_bps: 5.0,
        ..BASE
    },
    Preset {
        id: "refill",
        name: "Cheaper each time",
        about: "Balanced bids, one cent lower for each order already bought on a side.",
        refill_step: true,
        ..BASE
    },
];

pub fn find(id: &str) -> Option<Preset> {
    PRESETS.iter().find(|p| p.id == id).copied()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_are_unique_and_the_first_is_the_default() {
        assert_eq!(PRESETS[0].id, "spread-3");
        for (i, preset) in PRESETS.iter().enumerate() {
            assert_eq!(find(preset.id), Some(PRESETS[i]));
        }
        assert_eq!(find("nothing"), None);
    }
}

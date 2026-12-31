//! What the simulator knows beyond the books. A strategy that does not need it ignores it.

/// Arrays go Up then Down.
#[derive(Clone, Copy, Debug, Default)]
pub struct Signals {
    /// The price to beat.
    pub strike: Option<f64>,
    /// Last oracle price.
    pub spot: Option<f64>,
    /// Where Binance says the oracle is about to be.
    pub spot_ahead: Option<f64>,
    /// Average of the oracle prices already seen in the last minute.
    pub window_mean: Option<f64>,
    /// Typical move of the oracle in one second, in dollars.
    pub oracle_noise: f64,
    /// Binance move over the window of the strategy, in basis points.
    pub binance_bps: f64,
    /// For how long each best bid has been at its price.
    pub bid_age_ms: [i64; 2],
    /// Waiting bids filled in the last 60 seconds.
    pub buys_last_minute: u32,
    /// How far the price has moved against recent trades, in cents.
    pub toxicity: f64,
    /// Shares sold in this market.
    pub sold_shares: [f64; 2],
    /// What they were sold for, in dollars.
    pub sold_dollars: [f64; 2],
    /// Sides already sold to the buyers at once in this market.
    pub taken: [bool; 2],
}

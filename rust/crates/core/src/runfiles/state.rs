use std::collections::BTreeMap;

use serde::Serialize;
use serde_json::{Map, Value};

use crate::{Action, Side};

/// The content of `state.json`.
#[derive(Clone, Debug, Serialize)]
pub struct BotState {
    pub schema: u32,
    pub bot: String,
    pub mode: Mode,
    pub status: Status,
    pub reason: Option<String>,
    pub pid: u32,
    pub started: i64,
    pub time: i64,
    pub market: Option<MarketState>,
    /// Age of the last message of each feed, in milliseconds.
    pub feeds: BTreeMap<String, i64>,
    pub limits: Vec<Limit>,
    pub strategies: Vec<StrategyState>,
}

impl BotState {
    pub const SCHEMA: u32 = 1;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    /// No order is sent.
    Paper,
    Real,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Status {
    Running,
    Stopped,
    /// A limit was reached.
    Halted,
}

#[derive(Clone, Debug, Serialize)]
pub struct MarketState {
    pub slug: String,
    pub asset: String,
    pub minutes: u32,
    /// Milliseconds since 1970, like every time in the files.
    pub start: i64,
    pub end: i64,
}

#[derive(Clone, Debug, Serialize)]
pub struct Limit {
    pub name: String,
    pub used: f64,
    pub max: f64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum StrategyKind {
    /// Follows the price.
    Price,
    /// Market making.
    Making,
}

#[derive(Clone, Debug, Serialize)]
pub struct StrategyState {
    pub id: String,
    pub name: String,
    pub about: String,
    pub kind: StrategyKind,
    pub settings: Map<String, Value>,
    pub cash: f64,
    pub profit: f64,
    pub fees: f64,
    pub trades: u64,
    pub won: u64,
    pub lost: u64,
    pub open: Vec<Position>,
    pub orders: Vec<OpenOrder>,
    /// `[time, profit]`, 300 points at most.
    pub curve: Vec<(i64, f64)>,
}

#[derive(Clone, Debug, Serialize)]
pub struct Position {
    pub side: Side,
    pub shares: f64,
    pub price: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct OpenOrder {
    pub side: Side,
    pub action: Action,
    pub price: f64,
    pub shares: f64,
}

//! What the bots need from an exchange. `real` talks to the service, `paper` simulates it
//! and `fake` follows a script in tests.

use std::future::Future;

use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::Action;

use crate::gate::Approved;

/// The answer to a new order.
#[derive(Clone, Debug, PartialEq)]
pub enum Placed {
    /// `shares` were traded at once for `money` dollars.
    Accepted { id: String, shares: f64, money: f64 },
    /// The order does not exist.
    Refused(String),
    /// Nobody knows whether the order exists: it counts as sent.
    Unknown(String),
}

/// The answer to a cancellation: only the ids listed as `done` are gone.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Cancelled {
    pub done: Vec<String>,
    pub failed: Vec<String>,
}

/// An order that waits in the book of the exchange.
#[derive(Clone, Debug, PartialEq)]
pub struct OpenInfo {
    pub id: String,
    pub token: String,
    pub action: Action,
    pub cents: i64,
    pub shares: f64,
    pub matched: f64,
}

/// Shares of one of our orders that were traded.
#[derive(Clone, Debug, PartialEq)]
pub struct Execution {
    pub trade: String,
    pub order: String,
    pub token: String,
    pub action: Action,
    pub price: f64,
    pub shares: f64,
    pub time_ms: i64,
    /// The trade did not go through after all.
    pub failed: bool,
}

/// What the exchange says about our orders.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Account {
    pub open: Vec<OpenInfo>,
    /// Orders asked about that no longer wait, with the shares they traded.
    pub closed: Vec<(String, f64)>,
    pub executions: Vec<Execution>,
}

/// News that arrives on its own.
#[derive(Clone, Debug, PartialEq)]
pub enum News {
    Execution(Execution),
    /// The order no longer waits.
    Gone(String),
    /// The connection that brings the news dropped.
    Lost,
}

pub trait Exchange: Send + Sync + 'static {
    /// Signs and sends. Called once per order: there is no second try.
    fn place(&self, order: Approved) -> impl Future<Output = Placed> + Send;

    fn cancel(&self, ids: Vec<String>) -> impl Future<Output = Result<Cancelled, String>> + Send;

    /// Cancels every order of this wallet on one token.
    fn cancel_token(&self, token: String) -> impl Future<Output = Result<(), String>> + Send;

    /// The orders and trades on these tokens since `since_ms`, and what became of `ids`.
    fn account(
        &self,
        tokens: Vec<String>,
        ids: Vec<String>,
        since_ms: i64,
    ) -> impl Future<Output = Result<Account, String>> + Send;

    /// Shares of a token in the wallet.
    fn holdings(&self, token: String) -> impl Future<Output = Result<f64, String>> + Send;

    /// A new market is about to be traded. Returns at once.
    fn prepare(&self, _market: &Market) {}

    /// Public market data, which only a simulated exchange needs.
    fn market_data(&self, _message: &ClobMessage, _now_ms: i64) -> Vec<News> {
        Vec::new()
    }
}

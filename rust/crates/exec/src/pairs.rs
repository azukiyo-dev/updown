//! Splitting dollars into pairs of Up and Down shares, and merging them back. A bot that
//! does it with real money brings something that can. On paper the engine does it itself.

use std::future::Future;
use std::pin::Pin;
use std::sync::Arc;

use anyhow::Result;

use crate::gate::Limits;
use crate::keys::Keys;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Change {
    Split,
    Merge,
}

/// What became of a split or a merge.
#[derive(Clone, Debug, PartialEq)]
pub enum Answer {
    /// It happened, for this many pairs.
    Done(f64),
    /// Nothing happened.
    Refused(String),
    /// Nobody knows: a split counts as spent, and nothing is tried again in the market.
    Unknown(String),
}

pub type Answered = Pin<Box<dyn Future<Output = Answer> + Send>>;

/// Asked from outside the hot path, one at a time. There is no second try.
pub trait Pairs: Send + Sync + 'static {
    fn run(&self, change: Change, market: &str, pairs: f64) -> Answered;
}

/// What a real run needs before it can split and merge.
pub trait Splitting: Send {
    /// Refuses, before the person is asked anything, what would make every split fail.
    fn check(&self, keys: &Keys) -> Result<()>;

    /// Asks the person at the terminal, once they confirmed the run.
    fn allow(self: Box<Self>, keys: &Keys, limits: Limits) -> Result<Arc<dyn Pairs>>;
}

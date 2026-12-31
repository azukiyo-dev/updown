//! Sends orders on the Up or Down markets, safely.
//!
//! Every order goes through one check of the limits (`gate`) before it reaches an
//! exchange. The exchange is a trait with three versions: `real`, `paper` and, for tests,
//! `fake`.

pub mod desk;
pub mod engine;
pub mod exchange;
#[cfg(any(test, feature = "fake"))]
pub mod fake;
pub mod feeds;
pub mod gate;
pub mod keys;
pub mod ledger;
pub mod pairs;
pub mod paper;
pub mod real;
pub mod runner;
mod secret;
pub mod start;
pub mod strategy;
mod user;

pub use secret::{clean, Secret};

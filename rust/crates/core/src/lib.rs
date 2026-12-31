//! What every program needs to follow an Up or Down market. Nothing here signs or sends orders.

pub mod binance;
pub mod book;
pub mod clob;
pub mod clock;
pub mod fair;
pub mod fills;
pub mod json;
pub mod market;
pub mod net;
pub mod oracle;
pub mod prices;
pub mod rules;
pub mod runfiles;
pub mod tape;
mod types;
pub mod ws;

pub use types::{Action, Side};

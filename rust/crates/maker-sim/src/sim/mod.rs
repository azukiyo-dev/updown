//! The simulation itself. It has no clock and no network: everything comes in as inputs.

mod account;
mod engine;
mod input;

pub(crate) use account::CURVE_POINTS;
pub use account::{Account, Bought, Hand};
pub use engine::{curve_points, Engine, Settings};
pub(crate) use engine::{mirrored_levels, shown};
pub use input::{replay, Input, Ticks, TICK_MS};
pub use updown_core::fills::{
    Fill, Model, Order, Orders, CANCEL_MS, LIVE_MS, NEW_LEVEL_QUEUE, SEND_MS,
};

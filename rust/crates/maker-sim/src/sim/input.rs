use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::Side;

use super::Engine;

/// Everything the engine can learn.
#[derive(Clone, Debug)]
pub enum Input {
    /// A new market opens.
    Market(Market),
    Book(ClobMessage),
    Oracle(OracleMessage),
    /// A Binance price.
    Binance(f64),
    /// The official result of a market.
    Winner {
        slug: String,
        side: Side,
    },
    /// Time passed.
    Tick,
}

pub const TICK_MS: i64 = 50;

/// Plays recorded inputs, each with its time in milliseconds, in time order. Ticks are
/// added between them as they would be live.
pub fn replay(engine: &mut Engine, inputs: impl IntoIterator<Item = (i64, Input)>) {
    let mut next_tick = None;
    for (at, input) in inputs {
        let tick = next_tick.get_or_insert(at);
        while *tick < at {
            engine.handle(*tick, Input::Tick);
            *tick += TICK_MS;
        }
        engine.handle(at, input);
    }
}

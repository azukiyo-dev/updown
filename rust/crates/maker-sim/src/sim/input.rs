use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::tape::Record;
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

impl Input {
    /// The line of a tape that says the same.
    pub fn record(&self) -> Record {
        match self.clone() {
            Input::Market(market) => Record::Market(market),
            Input::Book(message) => Record::Book(message),
            Input::Oracle(message) => Record::Oracle(message),
            Input::Binance(price) => Record::Binance(price),
            Input::Winner { slug, side } => Record::Winner { slug, side },
            Input::Tick => Record::Tick,
        }
    }

    /// `None` for the line that says the program stopped.
    pub fn from_record(record: Record) -> Option<Input> {
        Some(match record {
            Record::Market(market) => Input::Market(market),
            Record::Book(message) => Input::Book(message),
            Record::Oracle(message) => Input::Oracle(message),
            Record::Binance(price) => Input::Binance(price),
            Record::Winner { slug, side } => Input::Winner { slug, side },
            Record::Tick => Input::Tick,
            Record::Stop => return None,
        })
    }
}

/// Plays recorded inputs, each with its time in milliseconds, in time order. Ticks are
/// added between them as they would be live.
pub fn replay(engine: &mut Engine, inputs: impl IntoIterator<Item = (i64, Input)>) {
    let mut ticks = Ticks::default();
    for (at, input) in inputs {
        ticks.before(engine, at);
        engine.handle(at, input);
    }
}

/// The ticks of a recording that does not have them.
#[derive(Default)]
pub struct Ticks {
    next: Option<i64>,
}

impl Ticks {
    /// Gives the engine the ticks that come before `at`.
    pub fn before(&mut self, engine: &mut Engine, at: i64) {
        let next = self.next.get_or_insert(at);
        while *next < at {
            engine.handle(*next, Input::Tick);
            *next += TICK_MS;
        }
    }
}

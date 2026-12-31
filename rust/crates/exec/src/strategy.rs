//! What a bot decides. The engine does the rest: orders, limits and files.

use serde_json::{Map, Value};
use updown_core::book::Book;
use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::runfiles::StrategyKind;
use updown_core::{Action, Side};

use crate::exchange::News;
use crate::gate::Size;

/// Everything that reaches a bot.
#[derive(Debug)]
pub enum Input<E> {
    /// A new market starts.
    Market(Market),
    Book(ClobMessage),
    Oracle(OracleMessage),
    /// Binance price.
    Binance(f64),
    /// Data that only one bot reads.
    Extra(E),
    News(News),
    /// The result of a closed market.
    Winner {
        slug: String,
        side: Side,
    },
    Tick,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Wish {
    /// The order that should wait in the book for this side and direction, as
    /// `(cents, shares)`, or none.
    Rest {
        side: Side,
        action: Action,
        order: Option<(i64, f64)>,
    },
    /// Trade at once, up to a price.
    Take {
        side: Side,
        action: Action,
        cents: i64,
        size: Size,
    },
    /// Cancel every waiting order.
    PullAll,
    /// Turn pairs of Up and Down shares back into dollars. With real money, only a bot
    /// that brought `Pairs` does it.
    Merge { at_least: f64 },
    /// Turn dollars into pairs of Up and Down shares. The same holds.
    Split { pairs: f64 },
}

/// What the engine knows about the market that is open.
pub struct View<'a> {
    pub now_ms: i64,
    pub market: &'a Market,
    /// Up first.
    pub books: &'a [Book; 2],
    /// Shares held and dollars paid for them, Up first.
    pub held: [(f64, f64); 2],
    /// A purchase of this side is not over yet, or was just refused. Up first.
    pub buying: [bool; 2],
    /// Dollars in shares held and in waiting purchases, all markets together.
    pub at_risk: f64,
    /// False when a merge wished now would not be done.
    pub can_merge: bool,
}

impl View<'_> {
    pub fn seconds_left(&self) -> f64 {
        (self.market.end() * 1000 - self.now_ms) as f64 / 1000.0
    }
}

pub struct About {
    pub id: String,
    pub name: String,
    pub about: String,
    pub kind: StrategyKind,
    pub settings: Map<String, Value>,
}

pub trait Strategy: Send {
    type Extra: Send + 'static;

    fn about(&self) -> About;

    /// True when its orders wait in the book.
    fn rests(&self) -> bool;

    /// The feed that brought this data, so that the files of the run show its age.
    fn feed_of(&self, _extra: &Self::Extra) -> Option<&'static str> {
        None
    }

    /// Looks at one input and says what it wants. `view` is `None` between markets.
    fn on_input(
        &mut self,
        input: &Input<Self::Extra>,
        view: Option<&View>,
        now_ms: i64,
        wishes: &mut Vec<Wish>,
    );
}

//! What happens when the order book changes.

use updown_core::book::to_cents;
use updown_core::clob::ClobMessage;
use updown_core::runfiles::EventKind;
use updown_core::{Action, Side};

use super::{order_event, quoting, terms, Engine};

impl Engine {
    pub(super) fn on_book(&mut self, message: ClobMessage) {
        self.feed_ms.insert("book", self.now_ms);
        let now_ms = self.now_ms;
        if message == ClobMessage::Lost {
            self.cancel_where(|_| true, |_| true);
            if let Some(live) = &mut self.live {
                live.books = Default::default();
            }
            return;
        }
        let Some(live) = &mut self.live else {
            return;
        };
        match message {
            ClobMessage::Snapshot { token, bids, asks } => {
                let Some(side) = live.market.side_of(&token) else {
                    return;
                };
                live.books[side.index()].snapshot(&bids, &asks, now_ms);
            }
            ClobMessage::Change {
                token,
                side: action,
                price,
                shares,
            } => {
                let Some(side) = live.market.side_of(&token) else {
                    return;
                };
                live.books[side.index()].change(action, price, shares, now_ms);
                let cents = to_cents(price);
                // A level of one token is also a level of the other one, mirrored.
                let mirror = (side.other(), 100 - cents);
                let (bid, ask) = match action {
                    Action::Buy => ((side, cents), mirror),
                    Action::Sell => (mirror, (side, cents)),
                };
                for (action, (side, cents)) in [(Action::Buy, bid), (Action::Sell, ask)] {
                    let shown = quoting::shown(&live.books, side, action, cents);
                    for player in &mut self.players {
                        player.orders.shorten_queue(side, action, cents, shown);
                    }
                }
            }
            ClobMessage::Trade {
                token,
                price,
                shares,
                taker,
                time_ms,
            } => {
                let Some(side) = live.market.side_of(&token) else {
                    return;
                };
                let at_ms = if time_ms > 0 { time_ms } else { now_ms };
                self.on_trade(side, to_cents(price), shares, taker, at_ms);
                return;
            }
            ClobMessage::Lost => return,
        }
        self.refuse_crossing();
        self.requote_where(|p| p.config.on_book_change);
    }

    fn refuse_crossing(&mut self) {
        let Some(live) = &self.live else {
            return;
        };
        for player in &mut self.players {
            for side in Side::BOTH {
                let book = &live.books[side.index()];
                let (bid, ask) = (book.best_bid_cents(), book.best_ask_cents());
                for order in player.orders.refuse_crossing(side, bid, ask, self.now_ms) {
                    let mut refused = order_event(
                        self.now_ms,
                        EventKind::Refused,
                        player.about.id,
                        &live.market.slug,
                        terms(&order),
                    )
                    .text("It would have traded at once");
                    refused.delay = Some(self.now_ms - order.decided_ms);
                    self.events.push(refused);
                }
            }
        }
    }
}

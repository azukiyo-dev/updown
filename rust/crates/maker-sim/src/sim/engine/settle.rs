//! The end of a market: pairs are merged, the rest waits for the result.

use std::mem;

use updown_core::fair::winner;
use updown_core::market::Market;
use updown_core::runfiles::{round, Event, EventKind};
use updown_core::Side;

use super::{event, Engine, Player};
use crate::sim::Hand;

/// The official average of the end is looked for from 5 to 60 seconds after it.
const EARLY_FROM_MS: i64 = 5_000;
const EARLY_UNTIL_MS: i64 = 60_000;
/// After this long without an official result, what is left is counted as lost.
const GIVE_UP_MS: i64 = 3_600_000;

pub(super) struct Closed {
    pub market: Market,
    strike: Option<f64>,
    /// One per player, in the same order.
    pub hands: Vec<Hand>,
    /// The result worked out from the official average, before it is confirmed.
    pub provisional: Option<Side>,
    closed_ms: i64,
}

fn name(side: Side) -> &'static str {
    match side {
        Side::Up => "Up",
        Side::Down => "Down",
    }
}

/// The line that says what a market brought to a strategy.
fn settled(now_ms: i64, player: &Player, slug: &str, hand: &Hand, side: Option<Side>) -> Event {
    let mut settled = event(now_ms, EventKind::Settled, player.about.id, slug);
    settled.side = side;
    settled.profit = Some(round(hand.profit));
    settled
}

/// Pays a hand that still holds shares and counts its market.
fn pay(player: &mut Player, hand: &mut Hand, side: Option<Side>, now_ms: i64) {
    player.account.pay(hand, side);
    player.account.count(hand.profit);
    player.account.mark(now_ms);
}

impl Engine {
    /// Slugs of the markets whose official result is wanted.
    pub fn awaiting_result(&self) -> Vec<String> {
        self.closed.iter().map(|c| c.market.slug.clone()).collect()
    }

    pub(super) fn close(&mut self) {
        let Some(live) = self.live.take() else {
            return;
        };
        let slug = &live.market.slug;
        let mut hands = Vec::new();
        for player in &mut self.players {
            player.orders.clear();
            let mut hand = mem::take(&mut player.hand);
            let merge = player.account.merge(&mut hand);
            if let Some((pairs, profit)) = merge {
                let mut merged = event(self.now_ms, EventKind::Note, player.about.id, slug)
                    .text("Merged pairs of shares back into dollars");
                merged.shares = Some(round(pairs));
                merged.profit = Some(round(profit));
                self.events.push(merged);
            }
            let finished = hand.used && !hand.is_holding();
            if merge.is_some() || finished {
                player.account.mark(self.now_ms);
            }
            if finished {
                player.account.count(hand.profit);
                self.events
                    .push(settled(self.now_ms, player, slug, &hand, None));
            }
            hands.push(hand);
        }
        if hands.iter().any(|h| h.used) {
            self.closed.push(Closed {
                strike: live.strike,
                market: live.market,
                hands,
                provisional: None,
                closed_ms: self.now_ms,
            });
        }
    }

    /// The average at the end of a market decides it, a few seconds after the end.
    pub(super) fn settle_early(&mut self) {
        for closed in &mut self.closed {
            let end_ms = closed.market.end() * 1000;
            let age = self.now_ms - end_ms;
            if closed.provisional.is_some() || !(EARLY_FROM_MS..=EARLY_UNTIL_MS).contains(&age) {
                continue;
            }
            let Some((start, end)) = closed.strike.zip(self.prices.average_at(end_ms)) else {
                continue;
            };
            let side = winner(start, end);
            closed.provisional = Some(side);
            for (player, hand) in self.players.iter_mut().zip(&mut closed.hands) {
                if hand.is_holding() {
                    pay(player, hand, Some(side), self.now_ms);
                    let line = settled(self.now_ms, player, &closed.market.slug, hand, Some(side));
                    self.events
                        .push(line.text("From the official average, to be confirmed"));
                }
            }
        }
    }

    pub(super) fn on_winner(&mut self, slug: &str, side: Side) {
        let Some(i) = self.closed.iter().position(|c| c.market.slug == slug) else {
            return;
        };
        let mut closed = self.closed.remove(i);
        for (player, hand) in self.players.iter_mut().zip(&mut closed.hands) {
            if hand.is_holding() {
                match closed.provisional {
                    None => {
                        pay(player, hand, Some(side), self.now_ms);
                        let line = settled(self.now_ms, player, slug, hand, Some(side));
                        self.events.push(line);
                    }
                    Some(wrong) if wrong != side => {
                        player.account.uncount(hand.profit);
                        player.account.correct(hand, wrong);
                        player.account.count(hand.profit);
                        player.account.mark(self.now_ms);
                        let text = format!("The result was corrected: {} won", name(side));
                        let line = settled(self.now_ms, player, slug, hand, Some(side));
                        self.events.push(line.text(text));
                    }
                    Some(_) => {}
                }
            }
            if hand.used {
                player.strategy.learn(&hand.bought, side);
            }
        }
    }

    pub(super) fn expire(&mut self) {
        let now_ms = self.now_ms;
        let old = |c: &Closed| now_ms - c.closed_ms > GIVE_UP_MS;
        while let Some(i) = self.closed.iter().position(old) {
            let mut closed = self.closed.remove(i);
            let slug = &closed.market.slug;
            if closed.provisional.is_some() {
                let mut note = Event::new(now_ms, EventKind::Note)
                    .text("No official result after one hour: the first result is kept");
                note.market = Some(slug.clone());
                self.events.push(note);
                continue;
            }
            for (player, hand) in self.players.iter_mut().zip(&mut closed.hands) {
                if hand.is_holding() {
                    pay(player, hand, None, now_ms);
                    let line = settled(now_ms, player, slug, hand, None);
                    self.events
                        .push(line.text("No result after one hour: counted as lost"));
                }
            }
        }
    }
}

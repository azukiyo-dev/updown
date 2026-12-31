//! A public trade may fill some of our waiting orders.

use updown_core::rules::maker_rebate;
use updown_core::runfiles::{round, EventKind};
use updown_core::{Action, Side};

use super::{order_event, Engine, Player};
use crate::sim::{Bought, Fill};

impl Engine {
    pub(super) fn on_trade(
        &mut self,
        side: Side,
        cents: i64,
        shares: f64,
        taker: Action,
        at_ms: i64,
    ) {
        let Some(live) = &self.live else {
            return;
        };
        let seconds_left = live.seconds_left(self.now_ms);
        let middle = live.middle_cents();
        for player in &mut self.players {
            for fill in player.orders.on_trade(side, cents, shares, taker, at_ms) {
                let Some(booked) = book_fill(player, &fill, seconds_left) else {
                    continue;
                };
                if booked.kind == EventKind::Fill {
                    if fill.action == Action::Buy {
                        player.memory.bought(self.now_ms);
                    }
                    if let Some(middle) = middle.filter(|_| player.config.marks_toxicity) {
                        let good_if_up = (fill.side == Side::Up) == (fill.action == Action::Buy);
                        player.memory.traded(self.now_ms, good_if_up, middle);
                    }
                }
                let mut line = order_event(
                    self.now_ms,
                    booked.kind,
                    player.about.id,
                    &live.market.slug,
                    (fill.side, fill.action, fill.cents, booked.shares),
                );
                line.profit = booked.profit.map(round);
                line.text = booked.text.map(String::from);
                self.events.push(line);
            }
        }
    }
}

/// What a fill did to the account.
struct Booked {
    kind: EventKind,
    shares: f64,
    profit: Option<f64>,
    text: Option<&'static str>,
}

fn book_fill(player: &mut Player, fill: &Fill, seconds_left: i64) -> Option<Booked> {
    let price = fill.cents as f64 / 100.0;
    let mut booked = Booked {
        kind: EventKind::Fill,
        shares: fill.shares,
        profit: None,
        text: None,
    };
    match fill.action {
        Action::Buy => {
            let bought = player
                .account
                .buy(&mut player.hand, fill.side, fill.cents, fill.shares);
            if bought {
                player.hand.bought.push(Bought {
                    seconds_left,
                    side: fill.side,
                    cents: fill.cents,
                    shares: fill.shares,
                });
            } else if player.said_short {
                return None;
            } else {
                player.said_short = true;
                booked.kind = EventKind::Refused;
                booked.text = Some("Not enough money");
            }
        }
        Action::Sell => {
            let shares = fill.shares.min(player.hand.shares[fill.side.index()]);
            let rebate = maker_rebate(price, shares);
            let (sold, profit) =
                player
                    .account
                    .sell(&mut player.hand, fill.side, fill.cents, shares, -rebate)?;
            booked.shares = sold;
            booked.profit = Some(profit);
        }
    }
    Some(booked)
}

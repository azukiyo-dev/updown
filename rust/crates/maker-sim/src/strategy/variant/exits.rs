//! Sales that take the bids at once, to get rid of shares with no pair.

use updown_core::Side;

use super::pairs::{condemned, fair};
use super::{Rules, Style};
use crate::strategy::{Signals, View};

pub fn take(rules: &Rules, view: &View, signals: &Signals) -> Option<(Side, f64)> {
    let mut open = Side::BOTH
        .into_iter()
        .filter(|side| !signals.taken[side.index()]);
    if rules.exit_excess_orders > 0.0 {
        open.find_map(|side| exit(rules, view, side))
    } else if rules.style == Style::PairSeller && rules.dump_by_taking {
        open.find_map(|side| dump(rules, view, signals, side))
    } else {
        None
    }
}

/// Sells a large excess near the end when the loss is small enough.
fn exit(rules: &Rules, view: &View, side: Side) -> Option<(Side, f64)> {
    let excess = view.excess(side).max(0.0);
    let early = rules.exit_last_seconds > 0 && view.seconds_left > rules.exit_last_seconds;
    if excess / rules.order_shares <= rules.exit_excess_orders || early {
        return None;
    }
    let bid = view.book(side).best_bid_cents()?;
    let loss = view.average_cents(side) - bid;
    (loss <= rules.exit_loss_cents).then(|| (side, rules.order_shares.min(excess)))
}

/// Sells the unpaired shares of a side the model gives up on.
fn dump(rules: &Rules, view: &View, signals: &Signals, side: Side) -> Option<(Side, f64)> {
    let early = rules
        .dump_last_seconds
        .is_some_and(|seconds| view.seconds_left > seconds);
    let unpaired = view.excess(side);
    if early || unpaired < 1.0 {
        return None;
    }
    let fair = fair(rules, view, signals, side)?;
    condemned(rules, fair).then_some((side, unpaired))
}

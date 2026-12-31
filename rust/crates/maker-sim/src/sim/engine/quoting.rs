//! Asks a strategy for its orders and makes the waiting orders match them.

use updown_core::book::{to_cents, Book};
use updown_core::prices::Prices;
use updown_core::rules::taker_fee;
use updown_core::runfiles::{round, Event, EventKind};
use updown_core::{Action, Side};

use super::signals::MarketSignals;
use super::{event, order_event, terms, Engine, OpenMarket, Player};
use crate::sim::{Model, Order};
use crate::strategy::{Config, Quote, View};

/// Pairs are only split in the first minute of a market.
const SPLIT_WITHIN_SECONDS: i64 = 60;
/// Under this much money there is no split.
const SPLIT_LEAST: f64 = 10.0;

/// Shares already waiting at a price, counting the mirrored level of the other token.
pub(crate) fn shown(books: &[Book; 2], side: Side, action: Action, cents: i64) -> f64 {
    let (own, other) = (&books[side.index()], &books[side.other().index()]);
    match action {
        Action::Buy => own.bid_size(cents) + other.ask_size(100 - cents),
        Action::Sell => own.ask_size(cents) + other.bid_size(100 - cents),
    }
}

/// What taking the bids gets for `shares`: the average price in cents and the shares sold.
fn sweep_bids(book: &Book, shares: f64) -> Option<(i64, f64)> {
    let (mut left, mut received, mut sold) = (shares, 0.0, 0.0);
    for (price, size) in book.bids() {
        let cents = to_cents(price);
        if cents <= 0 || left <= 0.0 {
            break;
        }
        let taken = left.min(size);
        received += cents as f64 * taken;
        sold += taken;
        left -= taken;
    }
    (sold > 0.0).then(|| ((received / sold).round() as i64, sold))
}

fn view<'a>(
    live: &'a OpenMarket,
    market: &MarketSignals,
    player: &Player,
    seconds_left: i64,
) -> View<'a> {
    View {
        books: [&live.books[0], &live.books[1]],
        seconds_left,
        market_seconds: live.market.seconds(),
        shares: player.hand.shares,
        costs: player.hand.cost,
        price_noise: live.noise,
        chance_up: market.chance_up,
        window_started: market.window_mean.is_some(),
    }
}

/// Whether the waiting orders have to make way for the wanted ones.
fn must_move(
    config: &Config,
    differs_since: &mut Option<i64>,
    waiting: &[i64],
    wanted: &[&Quote],
    now_ms: i64,
) -> bool {
    let prices = waiting.iter().copied();
    let same = prices.clone().eq(wanted.iter().map(|q| q.cents));
    let near = config.keep_within_cents;
    let close = near > 0
        && waiting.len() == wanted.len()
        && prices.zip(wanted).all(|(c, q)| (c - q.cents).abs() <= near);
    if same || close {
        *differs_since = None;
        return false;
    }
    // Placing a first order or removing all of them does not have to wait.
    if config.change_after_ms > 0 && !waiting.is_empty() && !wanted.is_empty() {
        let since = *differs_since.get_or_insert(now_ms);
        if now_ms - since < config.change_after_ms {
            return false;
        }
    }
    *differs_since = None;
    true
}

impl Engine {
    /// Cancels the orders that `pick` chooses, for the players that `applies` chooses.
    pub(super) fn cancel_where(
        &mut self,
        applies: impl Fn(&Player) -> bool,
        pick: impl Fn(&Order) -> bool,
    ) {
        let slug = self.live.as_ref().map_or("", |l| l.market.slug.as_str());
        let delay = self.model.send_ms + self.model.cancel_ms;
        for player in self.players.iter_mut().filter(|p| applies(p)) {
            let cancelled = player.orders.cancel(self.now_ms, &pick);
            if self.settings.log_orders {
                let id = player.about.id;
                let events = cancelled
                    .iter()
                    .map(|o| cancel_event(self.now_ms, id, slug, o, delay));
                self.events.extend(events);
            }
        }
    }

    pub(super) fn requote_where(&mut self, due: impl Fn(&Player) -> bool) {
        let Some(live) = &self.live else {
            return;
        };
        let mut quoter = Quoter {
            live,
            market: MarketSignals::new(live, &self.prices, self.basis, self.now_ms),
            prices: &self.prices,
            now_ms: self.now_ms,
            log_orders: self.settings.log_orders,
            model: self.model,
            events: &mut self.events,
        };
        for player in self.players.iter_mut().filter(|p| due(p)) {
            quoter.requote(player);
        }
    }
}

fn cancel_event(now_ms: i64, id: &str, slug: &str, order: &Order, delay: i64) -> Event {
    let mut cancel = order_event(now_ms, EventKind::Cancel, id, slug, terms(order));
    cancel.delay = Some(delay);
    cancel
}

struct Quoter<'a> {
    live: &'a OpenMarket,
    market: MarketSignals,
    prices: &'a Prices,
    now_ms: i64,
    log_orders: bool,
    model: Model,
    events: &'a mut Vec<Event>,
}

impl Quoter<'_> {
    fn requote(&mut self, player: &mut Player) {
        let seconds_left = self.live.seconds_left(self.now_ms);
        player.quoted_ms = self.now_ms;
        player.orders.purge(self.now_ms);
        if seconds_left <= player.config.stop_seconds {
            let cancelled = player.orders.cancel(self.now_ms, |_| true);
            self.log_cancels(player.about.id, &cancelled);
            return;
        }
        if !self.live.books.iter().all(Book::is_ready) {
            return;
        }
        if player.config.marks_toxicity {
            if let Some(middle) = self.live.middle_cents() {
                player.memory.judge(self.now_ms, middle);
            }
        }
        self.take(player, seconds_left);
        self.split(player, seconds_left);

        let signals = self.market.of(player, self.prices, self.now_ms);
        let view = view(self.live, &self.market, player, seconds_left);
        let mut wanted = player.strategy.quotes_with(&view, &signals);
        wanted.retain(|q| self.now_ms >= player.blocked_until[q.side.index()]);
        for side in Side::BOTH {
            for action in [Action::Buy, Action::Sell] {
                self.replace(player, side, action, &wanted);
            }
        }
    }

    /// Leaves the orders alone when their prices are the wanted ones, so they keep their
    /// place in the queue. Otherwise cancels them and places the new ones.
    fn replace(&mut self, player: &mut Player, side: Side, action: Action, wanted: &[Quote]) {
        let wanted: Vec<&Quote> = wanted
            .iter()
            .filter(|q| q.side == side && q.action == action)
            .collect();
        let same_kind = |o: &Order| o.side == side && o.action == action;
        let resting = player.orders.resting().filter(|o| same_kind(o));
        let waiting: Vec<i64> = resting.map(|o| o.cents).collect();
        let kind = usize::from(action == Action::Sell);
        let since = &mut player.memory.differs_since[side.index()][kind];
        if !must_move(&player.config, since, &waiting, &wanted, self.now_ms) {
            return;
        }
        let cancelled = player.orders.cancel(self.now_ms, same_kind);
        self.log_cancels(player.about.id, &cancelled);
        for quote in wanted {
            let shown = shown(&self.live.books, side, action, quote.cents);
            player
                .orders
                .place(side, action, quote.cents, quote.shares, shown, self.now_ms);
            if self.log_orders {
                let mut placed = order_event(
                    self.now_ms,
                    EventKind::Order,
                    player.about.id,
                    &self.live.market.slug,
                    (side, action, quote.cents, quote.shares),
                );
                placed.delay = Some(self.model.send_ms + self.model.live_ms);
                self.events.push(placed);
            }
        }
    }

    fn log_cancels(&mut self, id: &str, cancelled: &[Order]) {
        if self.log_orders {
            let slug = &self.live.market.slug;
            let delay = self.model.send_ms + self.model.cancel_ms;
            let events = cancelled
                .iter()
                .map(|o| cancel_event(self.now_ms, id, slug, o, delay));
            self.events.extend(events);
        }
    }

    /// A sale that takes the bids at once and pays the fee.
    fn take(&mut self, player: &mut Player, seconds_left: i64) {
        let signals = self.market.of(player, self.prices, self.now_ms);
        let view = view(self.live, &self.market, player, seconds_left);
        let Some((side, wanted)) = player.strategy.take_with(&view, &signals) else {
            return;
        };
        if player.taken[side.index()] {
            return;
        }
        let shares = wanted.min(player.hand.shares[side.index()]);
        let Some((cents, shares)) = sweep_bids(&self.live.books[side.index()], shares) else {
            return;
        };
        let fee = taker_fee(cents as f64 / 100.0, shares);
        let Some((sold, profit)) = player
            .account
            .sell(&mut player.hand, side, cents, shares, fee)
        else {
            return;
        };
        player.taken[side.index()] = true;
        let mut fill = order_event(
            self.now_ms,
            EventKind::Fill,
            player.about.id,
            &self.live.market.slug,
            (side, Action::Sell, cents, sold),
        )
        .text("Sold at once to the buyers");
        fill.fee = Some(round(fee));
        fill.profit = Some(round(profit));
        self.events.push(fill);
    }

    fn split(&mut self, player: &mut Player, seconds_left: i64) {
        if player.config.split_pairs <= 0.0
            || player.split_done
            || seconds_left <= self.live.market.seconds() - SPLIT_WITHIN_SECONDS
            || player.account.cash < SPLIT_LEAST
        {
            return;
        }
        let pairs = player.config.split_pairs.min(player.account.cash.floor());
        player.account.split(&mut player.hand, pairs);
        player.split_done = true;
        let mut split = event(
            self.now_ms,
            EventKind::Note,
            player.about.id,
            &self.live.market.slug,
        )
        .text("Split dollars into pairs of shares");
        split.shares = Some(pairs);
        self.events.push(split);
    }
}

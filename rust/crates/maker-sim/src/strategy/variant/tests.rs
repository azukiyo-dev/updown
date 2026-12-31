//! What the variants quote on books written by hand.

use updown_core::book::Book;
use updown_core::fair::{chance_up, FairInput};
use updown_core::{Action, Side};

use super::Variant;
use crate::sim::Bought;
use crate::strategy::{presets, Quote, Signals, Strategy, View};

/// A moment of a five minute market: Up 40 to 44, Down 56 to 60, five shares on each.
struct Moment {
    books: [Book; 2],
    seconds_left: i64,
    shares: [f64; 2],
    costs: [f64; 2],
    chance: Option<f64>,
    window_started: bool,
    signals: Signals,
}

fn book(bid: i64, ask: i64, bid_shares: f64) -> Book {
    let mut book = Book::default();
    book.snapshot(
        &[(bid as f64 / 100.0, bid_shares)],
        &[(ask as f64 / 100.0, 5.0)],
        1,
    );
    book
}

impl Moment {
    fn new() -> Moment {
        Moment {
            books: [book(40, 44, 5.0), book(56, 60, 5.0)],
            seconds_left: 150,
            shares: [0.0; 2],
            costs: [0.0; 2],
            chance: None,
            window_started: false,
            signals: Signals {
                oracle_noise: 3.0,
                bid_age_ms: [5000; 2],
                ..Signals::default()
            },
        }
    }

    fn books(mut self, up: (i64, i64), down: (i64, i64)) -> Moment {
        self.books = [book(up.0, up.1, 5.0), book(down.0, down.1, 5.0)];
        self
    }

    fn at(mut self, seconds_left: i64) -> Moment {
        self.seconds_left = seconds_left;
        self
    }

    /// Holds shares bought at an average price in cents.
    fn holds(mut self, side: Side, shares: f64, cents: i64) -> Moment {
        self.shares[side.index()] = shares;
        self.costs[side.index()] = shares * cents as f64 / 100.0;
        self
    }

    /// The oracle says `spot` for a price to beat of 100000.
    fn oracle(mut self, spot: f64, window_mean: Option<f64>) -> Moment {
        self.signals.strike = Some(100_000.0);
        self.signals.spot = Some(spot);
        self.signals.window_mean = window_mean;
        self.signals.oracle_noise = 10.0;
        self.window_started = window_mean.is_some();
        self.chance = chance_up(&FairInput {
            strike: 100_000.0,
            spot,
            window_mean,
            noise: 10.0,
            seconds_left: self.seconds_left,
        });
        self
    }

    fn view(&self) -> View<'_> {
        View {
            books: [&self.books[0], &self.books[1]],
            seconds_left: self.seconds_left,
            market_seconds: 300,
            shares: self.shares,
            costs: self.costs,
            price_noise: 1.0,
            chance_up: self.chance,
            window_started: self.window_started,
        }
    }

    fn quotes_of(&self, variant: &Variant) -> Vec<Quote> {
        variant.quotes_with(&self.view(), &self.signals)
    }

    fn quotes(&self, id: &str) -> Vec<Quote> {
        self.quotes_of(&variant(id))
    }

    fn bids(&self, id: &str, side: Side) -> Vec<i64> {
        self.prices(id, side, Action::Buy)
    }

    fn asks(&self, id: &str, side: Side) -> Vec<i64> {
        self.prices(id, side, Action::Sell)
    }

    fn prices(&self, id: &str, side: Side, action: Action) -> Vec<i64> {
        self.quotes(id)
            .iter()
            .filter(|q| q.side == side && q.action == action)
            .map(|q| q.cents)
            .collect()
    }

    fn take(&self, id: &str) -> Option<(Side, f64)> {
        variant(id).take_with(&self.view(), &self.signals)
    }
}

fn variant(id: &str) -> Variant {
    presets::find(id).unwrap_or_else(|| panic!("no preset {id}"))
}

/// Up is all but sure to win, in the last minute.
fn up_wins() -> Moment {
    Moment::new().at(50).oracle(110_000.0, Some(110_000.0))
}

fn sides(quotes: &[Quote]) -> Vec<Side> {
    quotes.iter().map(|q| q.side).collect()
}

#[test]
fn the_plain_book_variant_bids_at_the_best_bids() {
    let moment = Moment::new();
    assert_eq!(moment.bids("book-events", Side::Up), [40]);
    assert_eq!(moment.bids("book-events", Side::Down), [56]);
    assert_eq!(moment.bids("one-cent-under", Side::Up), [39]);
    assert_eq!(moment.bids("one-cent-over", Side::Up), [41]);
}

#[test]
fn the_model_names_the_favorite_and_the_outsider() {
    let id = "model-favorite-85-last-60s";
    assert!(Moment::new().at(50).quotes(id).is_empty());
    let moment = up_wins();
    assert_eq!(sides(&moment.quotes(id)), [Side::Up]);
    assert_eq!(moment.bids(id, Side::Up), [40]);
    assert_eq!(
        sides(&moment.quotes("model-outsider-15-last-60s")),
        [Side::Down]
    );
}

#[test]
fn the_side_that_will_lose_is_bid_lower_or_smaller() {
    let calm = Moment::new();
    assert_eq!(
        calm.quotes("losing-side-2c-lower"),
        calm.quotes("book-events")
    );
    assert_eq!(
        calm.quotes("losing-side-half-size"),
        calm.quotes("book-events")
    );

    let moment = up_wins();
    assert_eq!(moment.bids("losing-side-2c-lower", Side::Up), [40]);
    assert_eq!(moment.bids("losing-side-2c-lower", Side::Down), [54]);
    let halved = moment.quotes("losing-side-half-size");
    assert_eq!((halved[1].cents, halved[1].shares), (56, 2.0));
}

#[test]
fn late_in_the_market_the_price_or_the_side_changes() {
    assert_eq!(Moment::new().bids("late-2c-lower", Side::Up), [40]);
    assert_eq!(Moment::new().at(80).bids("late-2c-lower", Side::Up), [38]);

    let id = "then-favorite-85-at-90s";
    assert_eq!(Moment::new().quotes(id).len(), 2);
    assert_eq!(sides(&up_wins().quotes(id)), [Side::Up]);
    assert!(Moment::new().at(60).quotes(id).is_empty());
}

#[test]
fn a_window_starts_and_ends_the_quotes() {
    let id = "between-240s-and-60s";
    assert!(Moment::new().at(250).quotes(id).is_empty());
    assert_eq!(Moment::new().at(240).quotes(id).len(), 2);
    assert_eq!(variant(id).config().stop_seconds, 60);

    // Before the last minute the book names the favorite: Down at 58.
    let early = Moment::new().at(295);
    assert_eq!(
        sides(&early.quotes("open-favorite-55-first-15s")),
        [Side::Down]
    );
    assert_eq!(
        variant("open-favorite-55-first-15s").config().stop_seconds,
        285
    );
    let late = up_wins().at(8);
    assert_eq!(
        sides(&late.quotes("model-favorite-98-last-10s")),
        [Side::Up]
    );
    assert!(up_wins()
        .at(20)
        .quotes("model-favorite-98-last-10s")
        .is_empty());
}

#[test]
fn the_side_that_lags_is_bid_higher() {
    assert_eq!(Moment::new().bids("lagging-side-1c-up", Side::Up), [40]);
    let moment = Moment::new().holds(Side::Up, 10.0, 40);
    assert_eq!(moment.bids("lagging-side-1c-up", Side::Down), [57]);
    assert_eq!(moment.bids("lagging-side-1c-up", Side::Up), [40]);
}

#[test]
fn a_long_queue_is_not_joined() {
    let mut moment = Moment::new();
    assert_eq!(moment.quotes("queue-at-most-20").len(), 2);
    moment.books[0] = book(40, 44, 30.0);
    assert_eq!(sides(&moment.quotes("queue-at-most-20")), [Side::Down]);
}

#[test]
fn zones_bound_the_price_of_a_bid() {
    let moment = Moment::new();
    assert_eq!(sides(&moment.quotes("bids-at-most-50")), [Side::Up]);
    assert!(moment.quotes("bids-at-least-65").is_empty());
    let id = "bids-at-most-65-late-35";
    assert_eq!(Moment::new().at(250).quotes(id).len(), 2);
    assert!(Moment::new().at(100).quotes(id).is_empty());
    let cheap = Moment::new().books((30, 34), (66, 70)).at(100);
    assert_eq!(cheap.bids(id, Side::Up), [30]);
    assert_eq!(cheap.quotes(id).len(), 1);
}

#[test]
fn learning_drops_the_zones_that_lost() {
    let moment = Moment::new();
    let mut learns = variant("learn-bids");
    let mut reversed = variant("learn-reversed");
    let mut strict = variant("learn-bids-at-least-1c");
    assert_eq!(moment.quotes_of(&learns).len(), 2);
    assert!(moment.quotes_of(&reversed).is_empty());

    // Five bids at 40 and five at 56, 150 seconds left, on the side that lost.
    let lost = |side, cents| Bought {
        seconds_left: 150,
        side,
        cents,
        shares: 5.0,
    };
    for _ in 0..5 {
        for variant in [&mut learns, &mut reversed, &mut strict] {
            variant.learn(&[lost(Side::Up, 40)], Side::Down);
        }
    }
    assert!(moment.quotes_of(&learns).is_empty());
    assert_eq!(moment.quotes_of(&reversed).len(), 2);
    assert!(moment.quotes_of(&strict).is_empty());
}

#[test]
fn a_ladder_places_several_bids_on_each_side() {
    let moment = Moment::new();
    assert_eq!(moment.bids("ladder-3", Side::Up), [40, 39, 38]);
    assert_eq!(moment.bids("ladder-3-wide", Side::Up), [40, 38, 36]);
}

#[test]
fn accumulation_is_paced_sized_and_steered() {
    let mut busy = Moment::new();
    busy.signals.buys_last_minute = 4;
    assert!(busy.quotes("at-most-4-buys-a-minute").is_empty());
    busy.signals.buys_last_minute = 3;
    assert_eq!(busy.quotes("at-most-4-buys-a-minute").len(), 2);

    let held = Moment::new().holds(Side::Up, 10.0, 40);
    let up_shares = |id| held.quotes(id)[0].shares;
    assert_eq!(up_shares("growing-orders"), 10.0);
    assert_eq!(up_shares("shrinking-orders"), 1.0);
    // Two orders held: two cents higher, under the best ask.
    assert_eq!(held.bids("average-up", Side::Up), [42]);
    assert_eq!(held.bids("average-down-only", Side::Up), [40]);
    let cheaper = Moment::new().holds(Side::Up, 10.0, 38);
    assert_eq!(cheaper.bids("average-down-only", Side::Up), [38]);
    let dearer = Moment::new().holds(Side::Up, 10.0, 45);
    assert!(dearer.bids("average-up-only", Side::Up).is_empty());

    let empty = Moment::new();
    for id in [
        "average-up",
        "average-down-only",
        "growing-orders",
        "shrinking-orders",
    ] {
        assert_eq!(empty.quotes(id), empty.quotes("book-events"), "{id}");
    }
}

#[test]
fn recent_losses_lower_the_bids() {
    let mut moment = Moment::new();
    assert_eq!(moment.bids("cautious-after-losses", Side::Up), [40]);
    moment.signals.toxicity = 1.0;
    assert_eq!(moment.bids("cautious-after-losses", Side::Up), [37]);
    assert!(variant("cautious-after-losses").config().marks_toxicity);
}

#[test]
fn the_binance_price_moves_the_model_ahead_of_the_oracle() {
    let mut moment = Moment::new()
        .books((40, 60), (40, 60))
        .at(50)
        .oracle(100_000.0, Some(100_000.0));
    assert_eq!(
        moment.quotes("model-bids-binance-spot"),
        moment.quotes("model-bids")
    );
    moment.signals.spot_ahead = Some(100_060.0);
    let ahead = moment.bids("model-bids-binance-spot", Side::Up);
    let plain = moment.bids("model-bids", Side::Up);
    assert!(ahead > plain, "{ahead:?} and {plain:?}");
}

#[test]
fn a_binance_move_picks_a_side_or_stops_the_quotes() {
    let mut moment = Moment::new();
    assert_eq!(
        moment.quotes("binance-lead-5bps"),
        moment.quotes("book-events")
    );
    assert_eq!(
        moment.quotes("binance-calm-5bps"),
        moment.quotes("book-events")
    );
    moment.signals.binance_bps = 6.0;
    assert_eq!(sides(&moment.quotes("binance-lead-5bps")), [Side::Up]);
    assert_eq!(moment.bids("binance-lead-one-over", Side::Up), [41]);
    assert_eq!(sides(&moment.quotes("binance-lead-reversed")), [Side::Down]);
    assert!(moment.quotes("binance-calm-5bps").is_empty());
    assert_eq!(
        variant("binance-lead-5bps-1s").config().binance_window_ms,
        1000
    );
}

#[test]
fn a_variant_tells_the_engine_how_to_run_it() {
    let events = variant("book-events").config();
    assert!(events.on_book_change && events.every_ms == 1000);
    assert!(variant("book-moves").config().on_price_move);
    assert_eq!(variant("book-100ms").config().every_ms, 100);
    assert!(variant("book-oracle").config().cancel_on_oracle_move);
    assert_eq!(
        variant("binance-cancel-3bps")
            .config()
            .cancel_on_binance_bps,
        3.0
    );
    assert_eq!(
        variant("binance-5bps-block-3s").config().binance_block_ms,
        3000
    );
    // For asks the side at risk is the other one.
    assert!(
        variant("pairs-binance-cancel-5bps")
            .config()
            .binance_cancels_winning_side
    );
    assert!(
        !variant("pairs-binance-cancel-reversed")
            .config()
            .binance_cancels_winning_side
    );
    let patient = variant("pairs-keep-1c-wait-3s").config();
    assert_eq!(
        (patient.keep_within_cents, patient.change_after_ms),
        (1, 3000)
    );
    assert_eq!(variant("pairs-split-150").config().split_pairs, 150.0);
}

#[test]
fn a_variant_with_sales_asks_over_its_cost_or_the_model() {
    let held = Moment::new().holds(Side::Up, 8.0, 50);
    assert_eq!(held.asks("asks-events", Side::Up), [52]);
    assert_eq!(held.asks("asks-events", Side::Down), [0i64; 0]);
    // No model yet: the model price counts as 50.
    assert_eq!(held.asks("split-sell-at-model", Side::Up), [52]);
    assert!(held.bids("split-sell-at-model", Side::Up).is_empty());
}

#[test]
fn the_inventory_style_leans_away_from_what_it_holds() {
    let moment = Moment::new();
    assert_eq!(moment.bids("inventory-events", Side::Up), [41]);
    assert_eq!(moment.bids("inventory-events", Side::Down), [57]);
    let noisy = Moment::new().holds(Side::Up, 10.0, 41);
    let view_bids = |moment: &Moment, noise: f64| {
        let view = View {
            price_noise: noise,
            ..moment.view()
        };
        let quotes = variant("inventory-events").quotes_with(&view, &moment.signals);
        quotes.iter().map(|q| q.cents).collect::<Vec<_>>()
    };
    // Down is capped at 97 minus the 41 paid for Up.
    assert_eq!(view_bids(&noisy, 5.0), [38, 56]);
    assert_eq!(noisy.bids("inventory-events", Side::Up), [41]);
    assert_eq!(noisy.bids("inventory-lean", Side::Up), [39]);
}

#[test]
fn a_large_excess_is_sold_to_the_buyers_near_the_end() {
    let held = Moment::new().holds(Side::Up, 20.0, 42);
    let id = "sell-excess-60s-loss-3";
    assert_eq!(held.at(50).take(id), Some((Side::Up, 5.0)));
    assert_eq!(Moment::new().holds(Side::Up, 20.0, 42).take(id), None);
    let dear = Moment::new().holds(Side::Up, 20.0, 60).at(50);
    assert_eq!(dear.take(id), None);
    let mut done = Moment::new().holds(Side::Up, 20.0, 42).at(50);
    done.signals.taken = [true, false];
    assert_eq!(done.take(id), None);
}

/// A pair seller holding what is left of a split: Up 40 to 41, Down 59 to 60.
fn seller(up: f64, down: f64) -> Moment {
    Moment::new()
        .books((40, 41), (59, 60))
        .holds(Side::Up, up, 50)
        .holds(Side::Down, down, 50)
}

#[test]
fn a_pair_seller_asks_both_sides() {
    let moment = seller(100.0, 100.0);
    assert_eq!(moment.asks("pairs-at-ask", Side::Up), [41]);
    assert_eq!(moment.asks("pairs-at-ask", Side::Down), [60]);
    assert_eq!(moment.asks("pairs-2c-over-ask", Side::Up), [43]);
    assert!(moment.bids("pairs-at-ask", Side::Up).is_empty());
}

#[test]
fn a_pair_seller_keeps_both_sides_balanced() {
    // Twenty more Up sold than Down.
    let moment = seller(80.0, 100.0);
    assert_eq!(sides(&moment.quotes("pairs-excess-stop-10")), [Side::Down]);
    assert_eq!(moment.asks("pairs-excess-price-5", Side::Up), [45]);
    assert_eq!(moment.asks("pairs-excess-price-5", Side::Down), [60]);
}

#[test]
fn a_pair_seller_can_follow_the_model() {
    // Up is all but lost, long before the last minute.
    let moment = seller(100.0, 100.0).at(200).oracle(99_700.0, None);
    assert!(moment.asks("pairs-model-plus-3", Side::Down)[0] >= 90);
    assert_eq!(moment.asks("pairs-model-plus-3", Side::Up), [41]);
    assert_eq!(
        sides(&moment.quotes("pairs-sell-favorite-only")),
        [Side::Down]
    );
    assert_eq!(
        sides(&moment.quotes("pairs-sell-outsider-only")),
        [Side::Up]
    );
}

#[test]
fn a_pair_seller_has_windows_sizes_and_a_pace() {
    assert!(seller(100.0, 100.0).quotes("pairs-from-120s").is_empty());
    assert_eq!(
        seller(100.0, 100.0).at(100).quotes("pairs-from-120s").len(),
        2
    );

    let id = "pairs-40-a-minute-late-up";
    assert_eq!(seller(100.0, 100.0).at(100).asks(id, Side::Up), [41]);
    assert_eq!(seller(100.0, 100.0).at(20).asks(id, Side::Up), [43]);

    assert_eq!(
        seller(37.0, 100.0).quotes("pairs-all-at-once")[0].shares,
        37.0
    );
    let ladder = seller(12.0, 0.0).quotes("pairs-ladder");
    let shares: Vec<f64> = ladder.iter().map(|q| q.shares).collect();
    assert_eq!(shares, [5.0, 5.0, 2.0]);
    assert_eq!(
        seller(12.0, 0.0).asks("pairs-ladder", Side::Up),
        [41, 42, 43]
    );

    // 60 seconds into the market the quota is 40 shares a side.
    let mut paced = seller(100.0, 100.0).at(240);
    paced.signals.sold_shares = [39.0, 41.0];
    assert_eq!(sides(&paced.quotes("pairs-40-a-minute")), [Side::Up]);
    assert_eq!(
        sides(&paced.at(180).quotes("pairs-40-a-minute")),
        [Side::Up, Side::Down]
    );
}

#[test]
fn a_pair_floor_refuses_a_cheap_second_side() {
    // Nothing sold: each side is compared with half of 102.
    let mut moment = seller(100.0, 100.0);
    assert_eq!(sides(&moment.quotes("pair-floor-102")), [Side::Down]);
    assert_eq!(moment.asks("pair-floor-102", Side::Down), [60]);
    assert_eq!(sides(&moment.quotes("pair-floor-100")), [Side::Down]);
    assert_eq!(moment.quotes("pair-floor-102-second-leg").len(), 2);

    // Down sold at 65: Up needs 37.
    moment.signals.sold_shares = [0.0, 10.0];
    moment.signals.sold_dollars = [0.0, 6.5];
    assert_eq!(moment.asks("pair-floor-102", Side::Up), [41]);
    // Down sold at 55: Up needs 47.
    moment.signals.sold_dollars = [0.0, 5.5];
    assert!(moment.asks("pair-floor-102", Side::Up).is_empty());
    assert_eq!(moment.asks("pair-floor-102-raise", Side::Up), [47]);
    assert_eq!(moment.asks("pair-floor-102-reversed", Side::Up), [41]);
}

#[test]
fn a_pair_seller_dumps_the_excess_of_a_lost_side() {
    let moment = seller(100.0, 40.0).at(200).oracle(99_900.0, None);
    let id = "dump-excess-under-40";
    assert_eq!(moment.take(id), Some((Side::Up, 60.0)));
    assert_eq!(moment.take("dump-excess-under-40-last-60s"), None);
    assert_eq!(seller(100.0, 40.0).take(id), None);
    assert_eq!(moment.take("dump-excess-reversed"), None);
}

#[test]
fn oracle_steps_move_the_price_without_the_model() {
    let moment = Moment::new()
        .books((40, 70), (30, 60))
        .at(200)
        .oracle(100_100.0, None);
    assert_eq!(moment.bids("oracle-steps-bids", Side::Up), [59]);
    assert_eq!(moment.bids("oracle-steps-bids", Side::Down), [39]);
}

use updown_core::book::Book;
use updown_core::{Action, Side};

use super::*;

/// A book with one level of 10 shares on each side, in cents.
fn book(bid: i64, ask: i64) -> Book {
    let mut book = Book::default();
    let level = |cents: i64| [(cents as f64 / 100.0, 10.0)];
    book.snapshot(&level(bid), &level(ask), 1);
    book
}

struct Scene {
    up: Book,
    down: Book,
    seconds_left: i64,
    shares: [f64; 2],
    costs: [f64; 2],
    chance_up: Option<f64>,
    window_started: bool,
}

impl Default for Scene {
    fn default() -> Self {
        Scene {
            up: book(40, 45),
            down: book(55, 60),
            seconds_left: 200,
            shares: [0.0; 2],
            costs: [0.0; 2],
            chance_up: None,
            window_started: false,
        }
    }
}

impl Scene {
    fn view(&self) -> View<'_> {
        View {
            books: [&self.up, &self.down],
            seconds_left: self.seconds_left,
            market_seconds: 300,
            shares: self.shares,
            costs: self.costs,
            price_noise: 1.0,
            chance_up: self.chance_up,
            window_started: self.window_started,
        }
    }

    /// The quotes of one strategy as (side, action, cents).
    fn quotes(&self, id: &str) -> Vec<(Side, Action, i64)> {
        let strategy = select(&[id.to_string()]).unwrap().remove(0);
        strategy
            .quotes(&self.view())
            .iter()
            .map(|q| (q.side, q.action, q.cents))
            .collect()
    }
}

use Action::{Buy, Sell};
use Side::{Down, Up};

#[test]
fn ids_are_unique_and_every_strategy_explains_itself() {
    let all = all();
    assert_eq!(all.len(), 13);
    for (i, strategy) in all.iter().enumerate() {
        let about = strategy.about();
        assert!(!about.name.is_empty() && about.text.ends_with('.'));
        assert!(all[i + 1..].iter().all(|s| s.about().id != about.id));
        assert!(!strategy.settings().is_empty());
    }
}

#[test]
fn unknown_or_repeated_ids_are_refused() {
    assert!(select(&["nothing".into()]).is_err());
    assert!(select(&["ladder".into(), "ladder".into()]).is_err());
    assert_eq!(select(&[]).unwrap().len(), all().len());
}

#[test]
fn two_sided_waits_at_both_best_bids() {
    assert_eq!(
        Scene::default().quotes("two-sided"),
        [(Up, Buy, 40), (Down, Buy, 55)]
    );
}

#[test]
fn a_book_one_cent_wide_is_left_alone() {
    let scene = Scene {
        up: book(40, 41),
        ..Scene::default()
    };
    assert_eq!(scene.quotes("two-sided"), [(Down, Buy, 55)]);
}

#[test]
fn a_side_far_ahead_is_not_bought_and_the_other_respects_the_pair_cap() {
    let scene = Scene {
        shares: [20.0, 0.0],
        costs: [10.0, 0.0],
        ..Scene::default()
    };
    // Up cost 50 cents, so Down may cost 47 at most.
    assert_eq!(scene.quotes("two-sided"), [(Down, Buy, 47)]);
}

#[test]
fn micro_price_leans_to_the_thin_side() {
    let mut up = Book::default();
    up.snapshot(&[(0.40, 90.0)], &[(0.50, 10.0)], 1);
    let scene = Scene {
        up,
        ..Scene::default()
    };
    // Many buyers: the price points to 49, and it bids one cent under.
    assert_eq!(scene.quotes("micro-price")[0], (Up, Buy, 48));
}

#[test]
fn avellaneda_bids_lower_on_the_side_it_holds() {
    let empty = Scene::default();
    let loaded = Scene {
        shares: [10.0, 0.0],
        costs: [4.0, 0.0],
        ..Scene::default()
    };
    let up = |scene: &Scene| scene.quotes("avellaneda")[0].2;
    let down = |scene: &Scene| scene.quotes("avellaneda")[1].2;
    assert!(up(&loaded) <= up(&empty));
    assert!(down(&loaded) >= down(&empty));
    assert!(up(&empty) < 45 && down(&empty) < 60);
}

#[test]
fn what_is_held_is_offered_two_cents_over_its_cost() {
    let scene = Scene {
        shares: [5.0, 0.0],
        costs: [2.2, 0.0],
        ..Scene::default()
    };
    assert!(scene.quotes("pair-with-asks").contains(&(Up, Sell, 46)));
    assert!(scene.quotes("split-and-quote").contains(&(Up, Sell, 46)));
}

#[test]
fn fair_quotes_need_the_last_minute_and_a_gap() {
    let mut scene = Scene {
        chance_up: Some(0.60),
        ..Scene::default()
    };
    assert!(scene.quotes("fair-quotes").is_empty());
    scene.window_started = true;
    // Fair Up is 60 for a middle of 42: it bids, but stays under the ask.
    // Fair Down is 40 for a middle of 57: it bids under its fair price.
    assert_eq!(
        scene.quotes("fair-quotes"),
        [(Up, Buy, 44), (Down, Buy, 39)]
    );
    scene.chance_up = Some(0.44);
    assert!(scene.quotes("fair-quotes").is_empty());
}

#[test]
fn the_late_favorite_waits_for_the_last_three_minutes() {
    let mut scene = Scene {
        up: book(80, 83),
        down: book(17, 20),
        seconds_left: 181,
        ..Scene::default()
    };
    assert!(scene.quotes("late-favorite").is_empty());
    scene.seconds_left = 180;
    assert_eq!(scene.quotes("late-favorite"), [(Up, Buy, 80)]);
    // The model is trusted over the book once the last minute has begun.
    scene.chance_up = Some(0.30);
    scene.window_started = true;
    assert!(scene.quotes("late-favorite").is_empty());
}

#[test]
fn inventory_is_offered_over_the_fair_price_only_when_it_is_known() {
    let mut scene = Scene {
        shares: [20.0, 20.0],
        costs: [10.0, 10.0],
        ..Scene::default()
    };
    assert!(scene.quotes("sell-inventory").is_empty());
    scene.chance_up = Some(0.50);
    assert_eq!(
        scene.quotes("sell-inventory"),
        [(Up, Sell, 52), (Down, Sell, 56)]
    );
}

#[test]
fn the_ladder_has_three_levels_a_side() {
    let cents: Vec<i64> = Scene::default()
        .quotes("ladder")
        .iter()
        .map(|q| q.2)
        .collect();
    assert_eq!(cents, [40, 39, 38, 55, 54, 53]);
}

#[test]
fn split_pairs_are_offered_at_the_best_asks() {
    let scene = Scene {
        shares: [100.0, 100.0],
        costs: [50.0, 50.0],
        ..Scene::default()
    };
    assert_eq!(
        scene.quotes("split-pairs"),
        [(Up, Sell, 45), (Down, Sell, 60)]
    );
}

#[test]
fn the_extra_side_is_sold_late_and_only_for_a_small_loss() {
    let strategy = select(&["taker-exit".into()]).unwrap().remove(0);
    let mut scene = Scene {
        shares: [15.0, 0.0],
        costs: [6.3, 0.0],
        seconds_left: 61,
        ..Scene::default()
    };
    assert_eq!(strategy.take(&scene.view()), None);
    scene.seconds_left = 60;
    assert_eq!(strategy.take(&scene.view()), Some((Up, 5.0)));
    // Paid 44 for a best bid of 40: too much to lose.
    scene.costs = [6.6, 0.0];
    assert_eq!(strategy.take(&scene.view()), None);
    // Ten unpaired shares are not enough.
    scene.shares = [10.0, 0.0];
    scene.costs = [4.0, 0.0];
    assert_eq!(strategy.take(&scene.view()), None);
}

#[test]
fn a_zone_that_lost_is_no_longer_quoted() {
    let mut strategy = select(&["learned-zones".into()]).unwrap().remove(0);
    // Up is bid at 40 and Down at 70: two different zones of price.
    let scene = Scene {
        down: book(70, 75),
        ..Scene::default()
    };
    let bought = Bought {
        seconds_left: 200,
        side: Up,
        cents: 40,
        shares: 5.0,
    };
    for _ in 0..4 {
        strategy.learn(&[bought], Down);
    }
    assert_eq!(strategy.quotes(&scene.view()).len(), 2);
    strategy.learn(&[bought], Down);
    let quotes = strategy.quotes(&scene.view());
    assert_eq!(quotes.len(), 1);
    assert_eq!(quotes[0].side, Down);
}

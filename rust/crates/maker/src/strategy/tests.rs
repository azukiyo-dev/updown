use super::*;
use crate::presets::find;

const START: i64 = 1_767_268_800;
const EARLY: i64 = START * 1000 + 60_000;

struct Table {
    maker: Maker,
    market: Market,
    books: [Book; 2],
    held: [(f64, f64); 2],
    can_merge: bool,
}

impl Table {
    fn new(preset: &str, may_merge: bool) -> Table {
        let market = Market {
            slug: "m".into(),
            asset: "btc".into(),
            minutes: 5,
            start: START,
            up_token: "1".into(),
            down_token: "2".into(),
            condition_id: String::new(),
        };
        let mut books: [Book; 2] = Default::default();
        books[0].snapshot(&[(0.45, 50.0)], &[(0.49, 50.0)], EARLY);
        books[1].snapshot(&[(0.51, 50.0)], &[(0.55, 50.0)], EARLY);
        Table {
            maker: Maker::new(find(preset).unwrap(), 5.0, may_merge),
            market,
            books,
            held: [(0.0, 0.0); 2],
            can_merge: true,
        }
    }

    fn hears(&mut self, input: Input<()>, now_ms: i64) -> Vec<Wish> {
        let view = View {
            now_ms,
            market: &self.market,
            books: &self.books,
            held: self.held,
            buying: [false; 2],
            at_risk: 0.0,
            can_merge: self.can_merge,
        };
        let mut wishes = Vec::new();
        self.maker
            .on_input(&input, Some(&view), now_ms, &mut wishes);
        wishes
    }

    /// The orders wanted at the next quote on the clock.
    fn tick(&mut self, now_ms: i64) -> Vec<Wish> {
        self.maker.next_clock_ms = 0;
        self.hears(Input::Tick, now_ms)
    }
}

fn rest(side: Side, action: Action, order: Option<(i64, f64)>) -> Wish {
    Wish::Rest {
        side,
        action,
        order,
    }
}

fn bids(up: Option<i64>, down: Option<i64>) -> Vec<Wish> {
    vec![
        rest(Side::Up, Action::Buy, up.map(|p| (p, 5.0))),
        rest(Side::Down, Action::Buy, down.map(|p| (p, 5.0))),
    ]
}

fn oracle(value: f64, now_ms: i64) -> Input<()> {
    Input::Oracle(OracleMessage::Price {
        time_ms: now_ms,
        value,
    })
}

#[test]
fn it_bids_on_both_sides_until_the_last_seconds() {
    let mut table = Table::new("spread-3", false);
    assert_eq!(table.tick(EARLY), bids(Some(45), Some(51)));
    assert_eq!(table.tick((START + 288) * 1000), [Wish::PullAll]);
    table.books[1] = Book::default();
    assert!(table.tick(EARLY).is_empty());
}

#[test]
fn an_oracle_move_removes_the_bid_it_hurts_for_a_moment() {
    let mut table = Table::new("skew", false);
    assert!(table.hears(oracle(100.0, EARLY), EARLY).is_empty());
    let up = table.hears(oracle(101.0, EARLY + 10), EARLY + 10);
    assert_eq!(up, [rest(Side::Down, Action::Buy, None)]);
    assert_eq!(table.tick(EARLY + 100), bids(Some(45), None));
    assert_eq!(table.tick(EARLY + 510), bids(Some(45), Some(51)));
    // A preset that does not listen to the oracle keeps both bids.
    let mut deaf = Table::new("skew-no-oracle", false);
    deaf.hears(oracle(100.0, EARLY), EARLY);
    assert!(deaf.hears(oracle(101.0, EARLY + 10), EARLY + 10).is_empty());
}

#[test]
fn a_binance_move_leaves_only_the_favored_side() {
    let mut table = Table::new("step-in-lead", false);
    table.hears(Input::Binance(100_000.0), EARLY);
    assert_eq!(table.tick(EARLY), bids(Some(46), Some(52)));
    table.hears(Input::Binance(100_060.0), EARLY + 500);
    assert_eq!(table.tick(EARLY + 500), bids(Some(46), None));
}

#[test]
fn asks_are_offered_on_what_is_held() {
    let mut table = Table::new("duo", false);
    // Paid 50 cents a share: asks at 52, over the best bid of 45.
    table.held = [(12.0, 6.0), (3.0, 1.5)];
    let wishes = table.tick(EARLY);
    assert!(wishes.contains(&rest(Side::Up, Action::Sell, Some((52, 5.0)))));
    // Under the smallest order of the exchange: nothing to offer.
    assert!(wishes.contains(&rest(Side::Down, Action::Sell, None)));
}

#[test]
fn pairs_are_offered_when_they_may_not_be_merged() {
    for (preset, merged) in [("duo", true), ("duo", false), ("mix", true)] {
        let mut table = Table::new(preset, merged);
        table.held = [(7.0, 3.5), (6.0, 3.0)];
        let wishes = table.tick(EARLY);
        assert_eq!(wishes.contains(&Wish::Merge { at_least: 5.0 }), merged);
        let offered = wishes.contains(&rest(Side::Up, Action::Sell, Some((52, 5.0))));
        assert_eq!(offered, !merged);
    }
}

#[test]
fn pairs_that_cannot_be_merged_are_offered() {
    let mut table = Table::new("mix", true);
    table.held = [(7.0, 3.5), (6.0, 3.0)];
    table.can_merge = false;
    let wishes = table.tick(EARLY);
    assert!(wishes.contains(&rest(Side::Up, Action::Sell, Some((52, 5.0)))));
}

#[test]
fn a_new_market_splits_for_a_preset_that_splits() {
    for may_merge in [true, false] {
        for (preset, expected) in [("mix", vec![Wish::Split { pairs: 20.0 }]), ("duo", vec![])] {
            let mut table = Table::new(preset, may_merge);
            let market = table.market.clone();
            assert_eq!(table.hears(Input::Market(market), EARLY), expected);
        }
    }
}

#[test]
fn a_patient_strategy_waits_for_the_book_price_to_move() {
    let mut table = Table::new("skew-patient", false);
    let change = || {
        Input::Book(ClobMessage::Change {
            token: "1".into(),
            side: Action::Buy,
            price: 0.45,
            shares: 50.0,
        })
    };
    assert_eq!(table.hears(change(), EARLY), bids(Some(45), Some(51)));
    assert!(table.hears(change(), EARLY + 10).is_empty());
    // Far more buyers than sellers: the weighted price moves towards the ask.
    table.books[0].change(Action::Buy, 0.45, 500.0, EARLY + 20);
    assert!(!table.hears(change(), EARLY + 20).is_empty());
}

#[test]
fn the_anchor_uses_the_oracle_in_the_last_minute() {
    let mut table = Table::new("anchor", false);
    let before = START * 1000 - 1_000;
    table.hears(
        Input::Oracle(OracleMessage::Average {
            time_ms: before,
            value: 100.0,
        }),
        before,
    );
    let market = table.market.clone();
    table.hears(Input::Market(market), START * 1000);
    // Before the last minute: one cent under the middle of each book.
    assert_eq!(table.tick(EARLY), bids(Some(46), Some(52)));
    let late = (START + 250) * 1000;
    table.hears(oracle(150.0, late), late);
    assert_eq!(table.tick(late), bids(Some(48), Some(1)));
}

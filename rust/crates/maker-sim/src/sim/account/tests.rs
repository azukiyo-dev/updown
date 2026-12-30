use super::*;

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-9
}

/// Money plus what the hand cost must always equal the start plus the profit.
fn balanced(account: &Account, hand: &Hand) -> bool {
    near(
        account.cash + hand.cost[0] + hand.cost[1],
        100.0 + account.profit,
    )
}

#[test]
fn a_purchase_costs_the_price_less_the_rebate() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    assert!(account.buy(&mut hand, Side::Up, 50, 10.0));
    assert!(near(account.cash, 95.035));
    assert!(near(account.profit, 0.035));
    assert!(balanced(&account, &hand));
}

#[test]
fn a_purchase_without_enough_money_is_ignored() {
    let (mut account, mut hand) = (Account::new(2.0), Hand::default());
    assert!(!account.buy(&mut hand, Side::Up, 50, 5.0));
    assert_eq!((account.cash, account.trades, hand.used), (2.0, 0, false));
}

#[test]
fn the_winner_pays_a_dollar_a_share() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    account.buy(&mut hand, Side::Down, 40, 5.0);
    let rebate = account.profit;
    account.pay(&mut hand, Some(Side::Down));
    assert!(near(account.cash, 103.0 + rebate));
    assert!(near(account.profit, 3.0 + rebate));
    assert!(near(hand.profit, account.profit));
}

#[test]
fn the_loser_pays_nothing_and_a_correction_swaps_the_result() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    account.split(&mut hand, 10.0);
    account.sell(&mut hand, Side::Down, 60, 4.0, 0.0);
    account.pay(&mut hand, Some(Side::Down));
    let cash_if_down = account.cash;
    account.correct(&mut hand, Side::Down);
    assert!(near(account.cash, cash_if_down + 4.0));
    assert!(near(account.profit, account.cash - 100.0));
}

#[test]
fn pairs_merge_back_into_dollars() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    account.buy(&mut hand, Side::Up, 45, 10.0);
    account.buy(&mut hand, Side::Down, 50, 4.0);
    let before = account.profit;
    let (pairs, profit) = account.merge(&mut hand).unwrap();
    assert_eq!(pairs, 4.0);
    assert!(near(profit, 4.0 - 4.0 * 0.95));
    assert!(near(account.profit, before + profit));
    assert!(near(hand.shares[0], 6.0) && hand.shares[1] == 0.0);
    assert!(balanced(&account, &hand));
}

#[test]
fn split_pairs_merged_unsold_cost_nothing() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    account.split(&mut hand, 20.0);
    assert_eq!(account.cash, 80.0);
    account.merge(&mut hand);
    assert!(near(account.cash, 100.0) && near(account.profit, 0.0));
}

#[test]
fn a_sale_is_limited_to_what_is_held() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    account.split(&mut hand, 3.0);
    let (sold, profit) = account.sell(&mut hand, Side::Up, 70, 10.0, 0.0).unwrap();
    assert_eq!(sold, 3.0);
    assert!(near(profit, 0.6));
    assert!(account.sell(&mut hand, Side::Up, 70, 1.0, 0.0).is_none());
    assert!(balanced(&account, &hand));
}

#[test]
fn only_fees_count_as_fees() {
    let (mut account, mut hand) = (Account::new(100.0), Hand::default());
    account.split(&mut hand, 10.0);
    account.sell(&mut hand, Side::Up, 50, 5.0, -0.01);
    account.sell(&mut hand, Side::Down, 50, 5.0, 0.02);
    assert!(near(account.fees, 0.02));
    assert!(balanced(&account, &hand));
}

#[test]
fn the_curve_stays_under_its_limit_and_keeps_the_last_point() {
    let mut account = Account::new(1.0);
    for time in 0..2000 {
        account.mark(time);
    }
    assert!(account.curve.len() <= 300);
    assert_eq!(account.curve.first().unwrap().0, 0);
    assert_eq!(account.curve.last().unwrap().0, 1999);
}

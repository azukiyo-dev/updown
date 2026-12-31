//! A made-up market that several tests play.

use updown_core::clob::ClobMessage;
use updown_core::market::Market;
use updown_core::oracle::OracleMessage;
use updown_core::{Action, Side};
use updown_maker_sim::sim::{Input, TICK_MS};

pub const START: i64 = 1_800_000_000;
pub const SLUG: &str = "btc-updown-5m-1800000000";
fn book(token: &str, bid: i64, ask: i64, levels: i64) -> Input {
    let level = |cents: i64| (cents as f64 / 100.0, 30.0);
    let bids = (0..levels).map(|i| bid - i).filter(|&c| c > 0);
    let asks = (0..levels).map(|i| ask + i).filter(|&c| c < 100);
    Input::Book(ClobMessage::Snapshot {
        token: token.into(),
        bids: bids.map(level).collect(),
        asks: asks.map(level).collect(),
    })
}

fn trade(token: &str, cents: i64, taker: Action, time_ms: i64) -> Input {
    Input::Book(ClobMessage::Trade {
        token: token.into(),
        price: cents as f64 / 100.0,
        shares: 40.0,
        taker,
        time_ms,
    })
}

/// A market where the price drifts up and Up wins, with the ticks of a live run.
pub fn market(levels: i64) -> Vec<(i64, Input)> {
    let start = START * 1000;
    let mut inputs = vec![(
        start,
        Input::Market(Market {
            slug: SLUG.into(),
            asset: "btc".into(),
            minutes: 5,
            start: START,
            up_token: "up".into(),
            down_token: "down".into(),
            condition_id: String::new(),
        }),
    )];
    let average = |time_ms, value| Input::Oracle(OracleMessage::Average { time_ms, value });
    inputs.push((start, average(start, 60_000.0)));
    for second in 1..300 {
        let ms = start + second * 1000;
        let price = 60_000.0 + second as f64 * 0.1 + (second % 7) as f64 * 6.0 - 18.0;
        let oracle = OracleMessage::Price {
            time_ms: ms,
            value: price,
        };
        inputs.push((ms, Input::Oracle(oracle)));
        inputs.push((ms + 100, Input::Binance(price + 3.0)));
        let middle = match second {
            0..=99 => 42,
            100..=199 => 62,
            _ => 82,
        } + second % 3;
        inputs.push((ms + 200, book("up", middle - 2, middle + 2, levels)));
        inputs.push((ms + 210, book("down", 98 - middle, 102 - middle, levels)));
        let (token, cents, taker) = match second % 8 {
            1 => ("up", middle - 3, Action::Sell),
            3 => ("down", 97 - middle, Action::Sell),
            5 => ("up", middle + 3, Action::Buy),
            _ => ("down", 103 - middle, Action::Buy),
        };
        if second % 2 == 1 {
            inputs.push((ms + 700, trade(token, cents, taker, ms + 700)));
        }
    }
    inputs.push((start + 310_000, average(start + 300_000, 60_028.0)));
    let winner = Input::Winner {
        slug: SLUG.into(),
        side: Side::Up,
    };
    inputs.push((start + 320_000, winner));

    let mut with_ticks = Vec::new();
    let mut tick = start;
    for (at, input) in inputs {
        while tick < at {
            with_ticks.push((tick, Input::Tick));
            tick += TICK_MS;
        }
        with_ticks.push((at, input));
    }
    with_ticks
}

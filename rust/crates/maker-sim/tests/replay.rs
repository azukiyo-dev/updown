//! A whole market played from messages written by hand, up to the files of the run.

use std::fs;
use std::path::Path;

use serde_json::{json, Value};
use updown_core::runfiles::Status;
use updown_core::{binance, clob, market, oracle};
use updown_maker_sim::recorder::Recorder;
use updown_maker_sim::sim::{replay, Engine, Input, Settings};
use updown_maker_sim::strategy;

const START: i64 = 1_800_000_000;
const SLUG: &str = "btc-updown-5m-1800000000";

#[derive(Default)]
struct Tape(Vec<(i64, Input)>);

impl Tape {
    fn at(&mut self, ms: i64, input: Input) {
        self.0.push((START * 1000 + ms, input));
    }

    fn book_socket(&mut self, ms: i64, message: Value) {
        for parsed in clob::parse(&message.to_string()) {
            self.at(ms, Input::Book(parsed));
        }
    }

    fn book(&mut self, ms: i64, token: &str, bid: &str, ask: &str) {
        self.book_socket(
            ms,
            json!({"event_type": "book", "asset_id": token,
                   "bids": [{"price": bid, "size": "30"}],
                   "asks": [{"price": ask, "size": "30"}]}),
        );
    }

    fn trade(&mut self, ms: i64, token: &str, price: &str, taker: &str) {
        self.book_socket(
            ms,
            json!({"event_type": "last_trade_price", "asset_id": token, "price": price,
                   "size": "40", "side": taker,
                   "timestamp": (START * 1000 + ms).to_string()}),
        );
    }

    fn oracle_socket(&mut self, ms: i64, topic: &str, value: f64) {
        let message = json!({"topic": topic, "type": "update", "payload":
            {"symbol": "btc/usd", "timestamp": START * 1000 + ms, "value": value}});
        for parsed in oracle::parse(&message.to_string(), "btc") {
            self.at(ms, Input::Oracle(parsed));
        }
    }

    fn binance(&mut self, ms: i64, price: f64) {
        let message = json!({"s": "BTCUSDT", "b": price.to_string(), "a": price.to_string()});
        let price = binance::parse_book_ticker(&message.to_string(), "btc").unwrap();
        self.at(ms, Input::Binance(price));
    }
}

/// A market where the price drifts up and Up wins.
fn one_market() -> Vec<(i64, Input)> {
    let mut tape = Tape::default();
    let body = json!([{"clobTokenIds": "[\"111\",\"222\"]", "conditionId": "0x01"}]);
    let opened = market::parse_market(&body, "btc", 5, START).unwrap();
    tape.at(0, Input::Market(opened));
    tape.oracle_socket(0, "crypto_prices_twap_sixty", 60_000.0);

    for second in 1..300 {
        let ms = second * 1000;
        let wiggle = (second % 7) as f64 - 3.0;
        let price = 60_000.0 + second as f64 * 0.1 + wiggle;
        tape.oracle_socket(ms, "crypto_prices_chainlink", price);
        tape.binance(ms + 100, price);

        // The book leans to Up as the market goes on.
        let (up, down) = match second {
            0..=99 => (("0.40", "0.45"), ("0.55", "0.60")),
            100..=199 => (("0.60", "0.64"), ("0.36", "0.40")),
            _ => (("0.80", "0.84"), ("0.16", "0.20")),
        };
        if second % 4 == 1 {
            tape.book(ms + 200, "111", up.0, up.1);
            tape.book(ms + 200, "222", down.0, down.1);
        }
        // Sellers then buyers, one cent through the best prices.
        let cent = |price: &str, step: f64| format!("{:.2}", price.parse::<f64>().unwrap() + step);
        match second % 16 {
            3 => tape.trade(ms + 500, "111", &cent(up.0, -0.01), "SELL"),
            7 => tape.trade(ms + 500, "222", &cent(down.0, -0.01), "SELL"),
            11 => tape.trade(ms + 500, "111", &cent(up.1, 0.01), "BUY"),
            15 => tape.trade(ms + 500, "222", &cent(down.1, 0.01), "BUY"),
            _ => {}
        }
    }

    tape.oracle_socket(300_000, "crypto_prices_twap_sixty", 60_028.0);
    tape.at(310_000, Input::Tick);
    let result = json!([{"outcomePrices": "[\"1\",\"0\"]"}]);
    let side = market::parse_winner(&result).unwrap();
    tape.at(
        360_000,
        Input::Winner {
            slug: SLUG.into(),
            side,
        },
    );
    tape.0
}

/// Plays the market with every strategy and returns the two files.
fn run(folder: &str) -> (Value, Vec<Value>) {
    let runs = Path::new(env!("CARGO_TARGET_TMPDIR")).join(folder);
    let _ = fs::remove_dir_all(&runs);
    let settings = Settings {
        asset: "btc".into(),
        minutes: 5,
        cash: 300.0,
        log_orders: true,
    };
    let mut engine = Engine::new(settings, strategy::all());
    let mut recorder = Recorder::create(&runs, START * 1000).unwrap();
    replay(&mut engine, one_market());
    engine.stop((START + 361) * 1000, "end of replay");
    recorder.record(&mut engine, Status::Stopped, Some("end of replay"));

    let dir = recorder.dir();
    let state = fs::read_to_string(dir.join("state.json")).unwrap();
    let events = fs::read_to_string(dir.join("events.jsonl")).unwrap();
    let events = events
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    (serde_json::from_str(&state).unwrap(), events)
}

fn keys(value: &Value) -> Vec<&str> {
    let mut keys: Vec<&str> = value
        .as_object()
        .unwrap()
        .keys()
        .map(String::as_str)
        .collect();
    keys.sort_unstable();
    keys
}

fn is_side(value: &Value) -> bool {
    value == "up" || value == "down"
}

fn is_price(value: &Value) -> bool {
    value.as_f64().is_some_and(|p| (0.0..=1.0).contains(&p))
}

#[test]
fn the_state_file_has_the_documented_fields() {
    let (state, _) = run("state");
    assert_eq!(
        keys(&state),
        [
            "bot",
            "feeds",
            "limits",
            "market",
            "mode",
            "pid",
            "reason",
            "schema",
            "started",
            "status",
            "strategies",
            "time"
        ]
    );
    assert_eq!(state["schema"], 1);
    assert_eq!(state["bot"], "maker-sim");
    assert_eq!(state["mode"], "paper");
    assert_eq!(state["status"], "stopped");
    assert_eq!(state["reason"], "end of replay");
    assert_eq!(keys(&state["feeds"]), ["binance", "book", "oracle"]);

    let strategies = state["strategies"].as_array().unwrap();
    assert_eq!(strategies.len(), strategy::all().len());
    for s in strategies {
        assert_eq!(
            keys(s),
            [
                "about", "cash", "curve", "fees", "id", "kind", "lost", "name", "open", "orders",
                "profit", "settings", "trades", "won"
            ]
        );
        assert!(s["kind"] == "price" || s["kind"] == "making");
        assert!(s["curve"].as_array().unwrap().len() <= 300);
        // The market is settled: nothing is held, and the money matches the profit.
        assert_eq!(s["open"].as_array().unwrap().len(), 0, "{}", s["id"]);
        assert_eq!(s["orders"].as_array().unwrap().len(), 0);
        let cash = s["cash"].as_f64().unwrap();
        let profit = s["profit"].as_f64().unwrap();
        assert!((cash - 300.0 - profit).abs() < 1e-4, "{}", s["id"]);
    }
}

#[test]
fn every_strategy_trades_except_those_that_wait_for_a_gap() {
    let (state, _) = run("trades");
    for s in state["strategies"].as_array().unwrap() {
        if s["id"] == "fair-quotes" {
            continue;
        }
        assert!(s["trades"].as_u64().unwrap() > 0, "{}", s["id"]);
        let markets = s["won"].as_u64().unwrap() + s["lost"].as_u64().unwrap();
        assert_eq!(markets, 1, "{}", s["id"]);
    }
}

#[test]
fn the_events_file_has_one_documented_object_per_line() {
    let (_, events) = run("events");
    let allowed = [
        "time", "strategy", "market", "kind", "side", "action", "price", "shares", "fee", "profit",
        "delay", "text",
    ];
    let mut seen = Vec::new();
    for event in &events {
        assert!(keys(event).iter().all(|k| allowed.contains(k)), "{event}");
        for key in ["time", "strategy", "market", "kind"] {
            assert!(event.get(key).is_some(), "{event}");
        }
        let kind = event["kind"].as_str().unwrap();
        assert!(
            ["order", "fill", "cancel", "refused", "settled", "stopped", "note"].contains(&kind)
        );
        seen.push(kind);
        if let Some(side) = event.get("side") {
            assert!(is_side(side));
        }
        if let Some(price) = event.get("price") {
            assert!(is_price(price), "{event}");
        }
        if kind == "order" || kind == "fill" {
            assert!(event["shares"].as_f64().unwrap() > 0.0);
            assert!(event["action"] == "buy" || event["action"] == "sell");
        }
    }
    for kind in ["order", "fill", "cancel", "settled", "stopped", "note"] {
        assert!(seen.contains(&kind), "no {kind} event");
    }
}

#[test]
fn the_same_inputs_give_the_same_result() {
    let (first, first_events) = run("twice-a");
    let (second, second_events) = run("twice-b");
    assert_eq!(first["strategies"], second["strategies"]);
    assert_eq!(first_events, second_events);
}

//! The real client, against a server on this computer. Nothing leaves it.

use std::sync::{Arc, Mutex};

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use updown_core::clock::now_ms;
use updown_core::Side;

use super::*;
use crate::desk::Desk;
use crate::gate::{Freshness, Gate, Limits};
use crate::keys::{API_PASSPHRASE, API_SECRET, PRIVATE_KEY};
use crate::ledger::Ledger;

/// Values made up for these tests. They open nothing.
const TEST_KEY: &str = "0x0101010101010101010101010101010101010101010101010101010101010101";
const TEST_API_KEY: &str = "00000000-0000-4000-8000-000000000001";
const TEST_SECRET: &str = "dGVzdC1zZWNyZXQtdGVzdC1zZWNyZXQtdGVzdA==";
const TEST_PASSPHRASE: &str = "test-passphrase";

#[derive(Default)]
struct Server {
    /// `METHOD path` of every request.
    seen: Vec<String>,
    /// Status and body of the next answers to a new order. A status of 0 hangs up.
    orders: Vec<(u16, String)>,
    geoblock: String,
}

type Shared = Arc<Mutex<Server>>;

async fn answer(mut socket: TcpStream, server: Shared) {
    let mut request = Vec::new();
    let mut chunk = [0_u8; 4096];
    let (head, body_length) = loop {
        let n = socket.read(&mut chunk).await.unwrap_or(0);
        if n == 0 {
            return;
        }
        request.extend_from_slice(&chunk[..n]);
        let text = String::from_utf8_lossy(&request).to_string();
        if let Some(end) = text.find("\r\n\r\n") {
            let length = text[..end]
                .lines()
                .find_map(|l| {
                    l.to_lowercase()
                        .strip_prefix("content-length:")
                        .map(String::from)
                })
                .and_then(|v| v.trim().parse::<usize>().ok())
                .unwrap_or(0);
            break (end + 4, length);
        }
    };
    while request.len() < head + body_length {
        let n = socket.read(&mut chunk).await.unwrap_or(0);
        if n == 0 {
            break;
        }
        request.extend_from_slice(&chunk[..n]);
    }
    let text = String::from_utf8_lossy(&request).to_string();
    let mut words = text.split_whitespace();
    let method = words.next().unwrap_or("").to_string();
    let path = words
        .next()
        .unwrap_or("")
        .split('?')
        .next()
        .unwrap_or("")
        .to_string();

    let (status, body) = {
        let mut server = server.lock().unwrap();
        server.seen.push(format!("{method} {path}"));
        match (method.as_str(), path.as_str()) {
            ("POST", "/order") => server.orders.remove(0),
            ("GET", "/version") => (200, r#"{"version":2}"#.into()),
            ("GET", "/tick-size") => (200, r#"{"minimum_tick_size":0.01}"#.into()),
            ("GET", "/neg-risk") => (200, r#"{"neg_risk":false}"#.into()),
            ("GET", "/api/geoblock") => (200, server.geoblock.clone()),
            ("DELETE", "/orders") => (
                200,
                r#"{"canceled":["a"],"not_canceled":{"b":"order not found"}}"#.into(),
            ),
            _ => (500, "not expected".into()),
        }
    };
    if status == 0 {
        return;
    }
    let reply = format!(
        "HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\
         Connection: close\r\n\r\n{body}",
        body.len()
    );
    let _ = socket.write_all(reply.as_bytes()).await;
    let _ = socket.shutdown().await;
}

async fn server() -> (String, Shared) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    let server = Shared::default();
    let shared = server.clone();
    tokio::spawn(async move {
        while let Ok((socket, _)) = listener.accept().await {
            tokio::spawn(answer(socket, shared.clone()));
        }
    });
    (url, server)
}

fn keys() -> Keys {
    Keys::read(|name| {
        let value = match name {
            PRIVATE_KEY => TEST_KEY,
            API_KEY => TEST_API_KEY,
            API_SECRET => TEST_SECRET,
            API_PASSPHRASE => TEST_PASSPHRASE,
            _ => return None,
        };
        Some(value.to_string())
    })
    .unwrap()
}

fn order(kind: Kind, size: Size) -> Approved {
    let mut gate = Gate::new(Limits::default(), Ledger::default(), None, 5_000);
    let intent = Intent {
        market: "m".into(),
        ends: now_ms() / 1000 + 300,
        token: "123456789".into(),
        side: Side::Up,
        action: Action::Buy,
        kind,
        cents: 40,
        size,
    };
    let fresh = Freshness {
        book_age_ms: 0,
        account: true,
    };
    gate.approve(intent, fresh, now_ms()).unwrap()
}

/// The lines of `events.jsonl` after an order got this answer.
fn logged(answer: Placed) -> String {
    let gate = Gate::new(Limits::default(), Ledger::default(), None, 5_000);
    let mut desk = Desk::new(gate);
    let intent = order(Kind::Take, Size::Dollars(1.2)).intent().clone();
    let fresh = Freshness {
        book_age_ms: 0,
        account: true,
    };
    let number = desk.submit(intent, fresh, now_ms()).unwrap().number();
    desk.placed(number, answer, now_ms());
    serde_json::to_string(&desk.take_events()).unwrap()
}

fn posts(server: &Shared) -> usize {
    let server = server.lock().unwrap();
    server.seen.iter().filter(|r| *r == "POST /order").count()
}

#[tokio::test]
async fn each_answer_to_an_order_is_read_for_what_it_proves() {
    let (url, server) = server().await;
    let echo = format!("rejected {TEST_SECRET} {TEST_PASSPHRASE} {TEST_API_KEY} {TEST_KEY}");
    let matched = r#"{"success":true,"orderID":"0xabc","status":"matched",
        "makingAmount":"1.2","takingAmount":"3","errorMsg":""}"#;
    let waiting = r#"{"success":true,"orderID":"0xdef","status":"live",
        "makingAmount":"","takingAmount":"","errorMsg":""}"#;
    server.lock().unwrap().orders = vec![
        (400, serde_json::json!({ "error": echo }).to_string()),
        (500, "internal error".into()),
        (0, String::new()),
        (200, "not json".into()),
        (200, "null".into()),
        (200, matched.into()),
        (200, waiting.into()),
        (200, matched.replace("matched", "delayed")),
    ];
    let real = connect(&url, &keys(), true).await.unwrap();

    let take = || order(Kind::Take, Size::Dollars(1.2));
    let Placed::Refused(reason) = real.place(take()).await else {
        panic!("a 400 is a refusal");
    };
    assert!(reason.contains("rejected"));
    // What goes to the files of the run holds none of the keys.
    let written = logged(Placed::Refused(reason.clone()));
    for secret in [TEST_SECRET, TEST_PASSPHRASE, TEST_API_KEY, TEST_KEY] {
        assert!(!reason.contains(secret), "{reason}");
        assert!(!written.contains(secret), "{written}");
    }
    // A server error, a dropped connection, nonsense and an empty answer prove nothing.
    for _ in 0..4 {
        let placed = real.place(take()).await;
        assert!(matches!(placed, Placed::Unknown(_)), "{placed:?}");
    }
    assert_eq!(
        real.place(take()).await,
        Placed::Accepted {
            id: "0xabc".into(),
            shares: 3.0,
            money: 1.2
        }
    );
    assert_eq!(
        real.place(order(Kind::Rest, Size::Shares(5.0))).await,
        Placed::Accepted {
            id: "0xdef".into(),
            shares: 0.0,
            money: 0.0
        }
    );
    // An order the exchange holds back has not traded yet, as far as anyone knows.
    let held = real.place(take()).await;
    assert!(matches!(held, Placed::Unknown(_)), "{held:?}");
    // Each order was sent exactly once.
    assert_eq!(posts(&server), 8);

    let done = real.cancel(vec!["a".into(), "b".into()]).await.unwrap();
    assert_eq!(
        (done.done, done.failed),
        (vec!["a".into()], vec!["b".into()])
    );
}

#[tokio::test]
async fn a_bad_key_is_reported_without_being_quoted() {
    let bad = Keys::read(|name| (name == PRIVATE_KEY).then(|| "0xnot-a-key-at-all".into()));
    let message = format!("{:#}", wallet_address(&bad.unwrap()).unwrap_err());
    assert!(!message.contains("not-a-key-at-all"), "{message}");
}

#[test]
fn the_address_of_the_wallet_is_never_shown() {
    let address = wallet_address(&keys()).unwrap();
    assert_eq!(address.expose().len(), 42);
    assert_eq!(format!("{address:?}"), "***");
}

#[tokio::test]
async fn trading_stops_when_the_location_is_refused_or_unknown() {
    let (url, server) = server().await;
    let allowed = r#"{"blocked":false,"ip":"203.0.113.7","country":"XX","region":"YY"}"#;
    server.lock().unwrap().geoblock = allowed.into();
    check_location(&url, Some(&url)).await.unwrap();

    for body in [
        allowed.replace("false", "true"),
        "not json".into(),
        "{}".into(),
    ] {
        server.lock().unwrap().geoblock = body;
        let message = check_location(&url, Some(&url))
            .await
            .unwrap_err()
            .to_string();
        assert!(
            !message.contains("203.0.113.7") && !message.contains("XX"),
            "{message}"
        );
    }
    // Nobody answers.
    let closed = "http://127.0.0.1:1";
    assert!(check_location(&url, Some(closed)).await.is_err());
}

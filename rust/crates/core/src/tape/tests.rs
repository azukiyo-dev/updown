use std::fs;

use super::*;

fn market() -> Market {
    Market {
        slug: "btc-updown-5m-1800000000".into(),
        asset: "btc".into(),
        minutes: 5,
        start: 1_800_000_000,
        up_token: "111".into(),
        down_token: "222".into(),
        condition_id: "0xabc".into(),
    }
}

fn records() -> Vec<Record> {
    vec![
        Record::Market(market()),
        Record::Book(ClobMessage::Snapshot {
            token: "111".into(),
            bids: vec![(0.4, 30.0)],
            asks: vec![(0.45, 12.5)],
        }),
        Record::Book(ClobMessage::Change {
            token: "111".into(),
            side: Action::Sell,
            price: 0.44,
            shares: 3.0,
        }),
        Record::Book(ClobMessage::Trade {
            token: "222".into(),
            price: 0.55,
            shares: 7.0,
            taker: Action::Buy,
            time_ms: 1_800_000_001_234,
        }),
        Record::Book(ClobMessage::Lost),
        Record::Oracle(OracleMessage::Price {
            time_ms: 1,
            value: 60_000.5,
        }),
        Record::Oracle(OracleMessage::Average {
            time_ms: 2,
            value: 60_001.0,
        }),
        Record::Binance(60_002.25),
        Record::Winner {
            slug: "btc-updown-5m-1800000000".into(),
            side: Side::Down,
        },
        Record::Tick,
        Record::Stop,
    ]
}

#[test]
fn every_record_comes_back_as_it_was_written() {
    for (at, record) in records().into_iter().enumerate() {
        let text = line(at as i64, &record);
        assert!(!text.contains('\n'), "{text}");
        let (time, back) = parse_line(&text).unwrap();
        assert_eq!(time, at as i64, "{text}");
        match (&record, &back) {
            (Record::Market(written), Record::Market(read)) => {
                let mut expected = written.clone();
                expected.condition_id = String::new();
                assert_eq!(&expected, read);
            }
            _ => assert_eq!(record, back, "{text}"),
        }
    }
}

#[test]
fn a_market_line_holds_only_public_market_data() {
    let text = line(0, &Record::Market(market()));
    assert!(!text.contains("0xabc"), "{text}");
}

#[test]
fn a_damaged_line_is_not_read() {
    for text in ["", "{", "{\"t\":1}", "{\"tick\":true}", "[1]"] {
        assert!(parse_line(text).is_none(), "{text}");
    }
}

#[test]
fn a_written_file_starts_with_its_version_and_says_whether_it_has_ticks() {
    let path = std::env::temp_dir().join(format!("updown-tape-{}", std::process::id()));
    let mut writer = Writer::create(&path, true).unwrap();
    writer.write(5, &Record::Tick).unwrap();
    writer.flush().unwrap();
    let written = fs::read_to_string(&path).unwrap();
    let _ = fs::remove_file(&path);
    let mut lines = written.lines();
    assert_eq!(parse_header(lines.next().unwrap()), Some(true));
    assert_eq!(parse_line(lines.next().unwrap()), Some((5, Record::Tick)));
    assert_eq!(parse_header("{\"updown_tape\":99,\"ticks\":true}"), None);
    assert_eq!(parse_header(lines.next().unwrap_or("{}")), None);
}

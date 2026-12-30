use clap::Parser;

use super::*;

#[derive(Parser)]
struct Args {
    #[command(flatten)]
    options: Options,
}

fn parse(args: &[&str]) -> Result<Options, clap::Error> {
    Args::try_parse_from(std::iter::once("bot").chain(args.iter().copied())).map(|a| a.options)
}

const LIMITS: [&str; 8] = [
    "--max-order",
    "2",
    "--max-market",
    "10",
    "--max-day",
    "20",
    "--max-loss",
    "5",
];

#[test]
fn paper_is_the_default() {
    let options = parse(&[]).unwrap();
    assert!(!options.real);
    options.check().unwrap();
}

#[test]
fn real_mode_needs_the_four_limits() {
    let all: Vec<&str> = std::iter::once("--real").chain(LIMITS).collect();
    parse(&all).unwrap().check().unwrap();
    for missing in 0..4 {
        let mut some = all.clone();
        some.drain(1 + 2 * missing..3 + 2 * missing);
        let message = parse(&some).unwrap().check().unwrap_err().to_string();
        assert!(message.contains("--max-"), "{message}");
    }
    for bad in ["0", "-1", "nan", "inf", "lots"] {
        assert!(parse(&["--max-order", bad]).is_err(), "{bad}");
    }
}

#[test]
fn real_mode_cannot_be_pointed_at_another_server() {
    assert!(parse(&["--real", "--clob-url", "ws://127.0.0.1"]).is_err());
    assert!(parse(&["--real", "--gamma-url", "http://127.0.0.1"]).is_err());
    assert!(parse(&["--clob-url", "ws://127.0.0.1"]).is_ok());
}

#[test]
fn only_the_exact_phrase_at_a_terminal_starts() {
    let ask = |terminal, typed: &str| {
        let mut shown = Vec::new();
        let answer = confirm("the summary", terminal, typed.as_bytes(), &mut shown);
        (answer.is_ok(), String::from_utf8(shown).unwrap())
    };
    let (ok, shown) = ask(true, "trade real money\n");
    assert!(ok);
    assert!(shown.starts_with("the summary"));
    assert!(ask(true, "trade real money\r\n").0);
    for typed in [
        "",
        "\n",
        "yes\n",
        "Trade real money\n",
        "trade real money \n",
        " trade real money\n",
        "trade  real money\n",
    ] {
        assert!(!ask(true, typed).0, "{typed:?}");
    }
    // A file or another program cannot answer.
    let (ok, shown) = ask(false, "trade real money\n");
    assert!(!ok);
    assert!(shown.is_empty());
}

#[test]
fn two_bots_of_a_kind_cannot_share_a_wallet() {
    let dir = std::env::temp_dir().join(format!("updown-lock-{}", std::process::id()));
    let wallet = wallet_id("0x52908400098527886E0F7030069857D2E4169EE7");
    let first = lock(&dir, "maker", &wallet).unwrap();
    assert!(lock(&dir, "maker", &wallet).is_err());
    // Another kind of bot, or another wallet, may run.
    let _taker = lock(&dir, "taker", &wallet).unwrap();
    let _other = lock(&dir, "maker", &wallet_id("0xabc")).unwrap();
    drop(first);
    lock(&dir, "maker", &wallet).unwrap();
    let _ = std::fs::remove_dir_all(dir);
}

#[test]
fn the_name_of_a_wallet_is_stable_and_hides_the_address() {
    let address = "0x52908400098527886E0F7030069857D2E4169EE7";
    let id = wallet_id(address);
    assert_eq!(id, wallet_id(&address.to_lowercase()));
    assert_eq!(id.len(), 16);
    assert!(!address.to_lowercase().contains(&id));
    // Fixed by the FNV-1a rules, whatever the version of the compiler.
    assert_eq!(wallet_id("a"), "af63dc4c8601ec8c");
}

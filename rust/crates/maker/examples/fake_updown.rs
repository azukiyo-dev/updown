//! A stand-in for the `updown` command, for the tests of the maker. It answers what the
//! file `mode` of the data folder says, and writes there what it was given.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;
use std::time::Duration;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let after = |flag: &str| {
        args.iter()
            .position(|a| a == flag)
            .map(|i| args[i + 1].clone())
    };
    let data = after("--data").expect("--data");
    let folder = Path::new(&data);
    let mode = fs::read_to_string(folder.join("mode")).unwrap_or_default();
    let var = |name: &str| std::env::var(name).unwrap_or_default();
    note(folder, "calls", &args.join(" "));

    if args[0] == "permit" {
        match mode.trim() {
            "old" => std::process::exit(2),
            _ if args.contains(&"--help".to_string()) => {}
            "denied" => std::process::exit(1),
            _ => println!("{}", "7a".repeat(32)),
        }
        return;
    }
    let given = [
        "UPDOWN_PERMIT",
        "UPDOWN_PRIVATE_KEY",
        "UPDOWN_WALLET",
        "UPDOWN_SIGNATURE",
        "UPDOWN_RELAYER_KEY",
        "UPDOWN_RELAYER_ADDRESS",
    ]
    .map(var)
    .join(" ");
    note(folder, "env", &given);

    let (action, market, pairs) = (&args[0], &args[1], &args[2]);
    let mut result = "done";
    let mut real = true;
    let mut text = String::from("as asked");
    let mut named = action.clone();
    match mode.trim() {
        "refused" => (result, text) = ("refused", "Not enough money".into()),
        "unknown" => (result, text) = ("unknown", "No answer in time".into()),
        "paper" => real = false,
        "other" => named = "other".into(),
        "leaky" => (result, text) = ("refused", format!("bad call with {given}")),
        "silent" => std::thread::sleep(Duration::from_secs(60)),
        "broken" => return println!("Traceback (most recent call last):"),
        _ => {}
    }
    let answer = serde_json::json!({
        "result": result, "action": named, "market": market,
        "pairs": pairs.parse::<f64>().expect("pairs"), "real": real,
        "transaction": "", "hash": "", "text": text,
    });
    println!("{answer}");
    std::process::exit(match result {
        "done" => 0,
        "refused" => 1,
        _ => 3,
    });
}

fn note(folder: &Path, file: &str, line: &str) {
    let mut file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(folder.join(file))
        .expect("the data folder");
    writeln!(file, "{line}").expect("a line");
}

//! The ranking of a run, family by family, read from its files.

use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use serde_json::Value;

use crate::strategy;

/// The event the engine writes when it turns pairs back into dollars.
const MERGED: &str = "Merged pairs of shares back into dollars";

/// The newest run under `runs_dir` that has a state.
pub fn latest(runs_dir: &Path) -> Option<PathBuf> {
    let runs = fs::read_dir(runs_dir.join("maker-sim")).ok()?;
    runs.filter_map(|entry| Some(entry.ok()?.path()))
        .filter(|path| path.join("state.json").is_file())
        .max()
}

struct Line {
    id: String,
    profit: f64,
    /// The part of the profit that came from merged pairs.
    pairs: f64,
    trades: u64,
    won: u64,
    lost: u64,
    cash: f64,
}

pub fn report(folder: &Path, now_ms: i64) -> Result<String> {
    let path = folder.join("state.json");
    let text = fs::read_to_string(&path).with_context(|| format!("cannot read {path:?}"))?;
    let state: Value = serde_json::from_str(&text).context("state.json is not readable")?;
    let pairs = merged_profits(&folder.join("events.jsonl"))?;

    let lines: Vec<Line> = state["strategies"]
        .as_array()
        .context("state.json lists no strategy")?
        .iter()
        .map(|s| {
            let number = |key: &str| s[key].as_f64().unwrap_or(0.0);
            let count = |key: &str| s[key].as_u64().unwrap_or(0);
            let id = s["id"].as_str().unwrap_or("?").to_string();
            Line {
                pairs: pairs.get(&id).copied().unwrap_or(0.0),
                profit: number("profit"),
                trades: count("trades"),
                won: count("won"),
                lost: count("lost"),
                cash: number("cash"),
                id,
            }
        })
        .collect();

    let mut report = header(folder, &state, lines.len(), now_ms);
    let width = lines.iter().map(|l| l.id.len()).max().unwrap_or(0).max(8);
    for (title, mut family) in by_family(lines) {
        family.sort_by(|a, b| b.profit.total_cmp(&a.profit).then(a.id.cmp(&b.id)));
        report += &format!(
            "\n{title}\n  {:<width$} {:>9} {:>9} {:>9} {:>7} {:>5} {:>5} {:>5} {:>9}\n",
            "strategy", "profit", "pairs", "rest", "trades", "won", "lost", "win", "cash"
        );
        for line in family {
            let finished = line.won + line.lost;
            // Rounded to the nearest percent.
            let rate = (100 * line.won + finished / 2)
                .checked_div(finished)
                .map_or("-".to_string(), |percent| format!("{percent}%"));
            report += &format!(
                "  {:<width$} {:>+9.2} {:>+9.2} {:>+9.2} {:>7} {:>5} {:>5} {rate:>5} {:>9.2}\n",
                line.id,
                line.profit,
                line.pairs,
                line.profit - line.pairs,
                line.trades,
                line.won,
                line.lost,
                line.cash,
            );
        }
    }
    Ok(report)
}

fn header(folder: &Path, state: &Value, strategies: usize, now_ms: i64) -> String {
    let status = state["status"].as_str().unwrap_or("?");
    let age = (now_ms - state["time"].as_i64().unwrap_or(now_ms)).max(0) / 1000;
    let mut header = format!("Run {}\n", folder.display());
    header += &format!("{strategies} strategies, {status}");
    if status == "running" {
        header += &format!(", written {age} s ago");
    }
    if let Some(market) = state["market"]["slug"].as_str() {
        header += &format!(", market {market}");
    }
    if let Some(feeds) = state["feeds"].as_object().filter(|f| !f.is_empty()) {
        let feeds: Vec<String> = feeds
            .iter()
            .map(|(name, age)| format!("{name} {age} ms"))
            .collect();
        header += &format!("\nLast message of each feed: {}", feeds.join(", "));
    }
    header + "\n"
}

/// Profit of the merged pairs of each strategy.
fn merged_profits(events: &Path) -> Result<HashMap<String, f64>> {
    let mut profits = HashMap::new();
    if !events.is_file() {
        return Ok(profits);
    }
    let file = File::open(events).with_context(|| format!("cannot read {events:?}"))?;
    for line in BufReader::new(file).lines() {
        let line = line?;
        if !line.contains(MERGED) {
            continue;
        }
        let Ok(event) = serde_json::from_str::<Value>(&line) else {
            continue;
        };
        if let (Some(id), Some(profit)) = (event["strategy"].as_str(), event["profit"].as_f64()) {
            *profits.entry(id.to_string()).or_insert(0.0) += profit;
        }
    }
    Ok(profits)
}

/// The lines under the title of their family, in the order of the list of strategies.
fn by_family(lines: Vec<Line>) -> impl Iterator<Item = (String, Vec<Line>)> {
    let groups = strategy::families();
    let mut family_of = HashMap::new();
    for (order, group) in groups.iter().enumerate() {
        for strategy in &group.strategies {
            let title = format!("{} ({})", group.title, group.id);
            family_of.insert(strategy.about().id, (order, title));
        }
    }
    let mut families: BTreeMap<(usize, String), Vec<Line>> = BTreeMap::new();
    for line in lines {
        // A run made by another version can hold strategies that this one does not know.
        let key = family_of
            .get(line.id.as_str())
            .cloned()
            .unwrap_or_else(|| (groups.len(), "Other".into()));
        families.entry(key).or_default().push(line);
    }
    families
        .into_iter()
        .map(|((_, title), lines)| (title, lines))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn strategy(id: &str, profit: f64, won: u64, lost: u64) -> Value {
        json!({"id": id, "profit": profit, "cash": 300.0 + profit, "trades": 4,
               "won": won, "lost": lost})
    }

    fn run_folder(name: &str) -> PathBuf {
        let runs = std::env::temp_dir().join(format!("updown-stats-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&runs);
        let folder = runs.join("maker-sim").join("20260101-000000");
        fs::create_dir_all(&folder).unwrap();
        let state = json!({"status": "stopped", "time": 1000, "feeds": {"book": 40},
            "market": {"slug": "btc-updown-5m-1800000000"},
            "strategies": [strategy("ladder-2", -1.0, 0, 2), strategy("two-sided", 0.5, 1, 1),
                           strategy("ladder-3", 2.0, 3, 1), strategy("old-one", 0.0, 0, 0)]});
        fs::write(folder.join("state.json"), state.to_string()).unwrap();
        let merge = json!({"time": 5, "strategy": "ladder-3", "kind": "note",
                           "profit": 1.5, "text": MERGED});
        fs::write(folder.join("events.jsonl"), format!("{merge}\n{merge}\n")).unwrap();
        runs
    }

    #[test]
    fn the_ranking_goes_family_by_family_best_first() {
        let runs = run_folder("ranking");
        let folder = latest(&runs).unwrap();
        let report = report(&folder, 4000).unwrap();
        let at = |text: &str| {
            report
                .find(text)
                .unwrap_or_else(|| panic!("{text}\n{report}"))
        };
        assert!(at("4 strategies, stopped, market btc-updown-5m-1800000000") < at("book 40 ms"));
        assert!(at("Standard (standard)") < at("two-sided"));
        assert!(at("two-sided") < at("(ladders)"));
        assert!(at("ladder-3 ") < at("ladder-2 "));
        assert!(at("(ladders)") < at("Other"));
        let line = report.lines().find(|l| l.contains("ladder-3 ")).unwrap();
        let cells: Vec<&str> = line.split_whitespace().collect();
        assert_eq!(
            cells,
            ["ladder-3", "+2.00", "+3.00", "-1.00", "4", "3", "1", "75%", "302.00"]
        );
        fs::remove_dir_all(runs).unwrap();
    }

    #[test]
    fn no_run_gives_no_folder() {
        assert_eq!(latest(Path::new("no-such-folder")), None);
    }
}

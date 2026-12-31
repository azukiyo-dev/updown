//! What was spent today and what is held. Kept in a file so that a restart remembers it.

use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::path::Path;
use std::time::Duration;

use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use updown_core::Side;

/// The shares of one token.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Holding {
    pub side: Side,
    pub shares: f64,
    /// Dollars paid for them.
    pub cost: f64,
    /// Last price a buyer offered, used to count the loss.
    pub mark: f64,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct MarketLedger {
    /// When the market closes, in seconds since 1970.
    pub ends: i64,
    /// Counts against the limit per market: purchases and money in waiting orders.
    pub spent: f64,
    pub paid: f64,
    pub received: f64,
    /// Dollars split into pairs with real money, counted as soon as they are asked for.
    #[serde(default)]
    pub split: f64,
    /// By token.
    pub holdings: BTreeMap<String, Holding>,
}

impl MarketLedger {
    /// A pair of one Up and one Down share is worth a dollar whatever happens.
    pub fn value(&self) -> f64 {
        let held = |side: Side| {
            self.holdings
                .values()
                .filter(move |h| h.side == side)
                .fold((0.0, 0.0), |(shares, worth), h| {
                    (shares + h.shares, worth + h.shares * h.mark)
                })
        };
        let (up, up_worth) = held(Side::Up);
        let (down, down_worth) = held(Side::Down);
        let pairs = up.min(down);
        let alone = |shares: f64, worth: f64| {
            if shares > 0.0 {
                worth * (shares - pairs) / shares
            } else {
                0.0
            }
        };
        pairs + alone(up, up_worth) + alone(down, down_worth)
    }
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Ledger {
    /// The day the amounts are about, in universal time: `2026-01-31`.
    pub day: String,
    /// Counts against the limit per day.
    pub spent: f64,
    pub paid: f64,
    pub received: f64,
    /// By market name.
    pub markets: BTreeMap<String, MarketLedger>,
}

pub fn day_of(now_ms: i64) -> String {
    chrono::DateTime::from_timestamp_millis(now_ms)
        .unwrap_or_default()
        .format("%Y-%m-%d")
        .to_string()
}

impl Ledger {
    /// A missing file is an empty ledger. A file that cannot be read is an error: starting
    /// from zero would forget what was spent.
    pub fn load(path: &Path) -> Result<Ledger> {
        let text = match fs::read_to_string(path) {
            Ok(text) => text,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Ledger::default()),
            Err(e) => return Err(e).context("cannot read the spending file"),
        };
        serde_json::from_str(&text).with_context(|| {
            format!(
                "the spending file is damaged, look at it before starting: {}",
                path.display()
            )
        })
    }

    pub fn save(&self, path: &Path) -> io::Result<()> {
        let temporary = path.with_extension("tmp");
        fs::write(&temporary, serde_json::to_vec(self)?)?;
        // On Windows the rename fails while another program has the file open.
        let mut tries = 0;
        while let Err(e) = fs::rename(&temporary, path) {
            tries += 1;
            if tries == 5 {
                return Err(e);
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        Ok(())
    }

    /// Starts the amounts of a new day. What is held counts as bought today at its
    /// present value, and `waiting` is the money in open orders.
    pub fn roll(&mut self, day: String, waiting: f64) {
        if day == self.day {
            return;
        }
        // A ledger that was never used has nothing to start again from.
        if self.day.is_empty() {
            self.day = day;
            return;
        }
        for market in self.markets.values_mut() {
            market.paid = market.value();
            market.received = 0.0;
        }
        self.paid = self.value();
        self.received = 0.0;
        self.spent = waiting;
        self.day = day;
    }

    pub fn value(&self) -> f64 {
        self.markets.values().map(MarketLedger::value).sum()
    }

    /// Money lost today, with what is held counted at its present value.
    pub fn loss(&self) -> f64 {
        self.paid - self.received - self.value()
    }

    pub fn held(&self, token: &str) -> f64 {
        self.markets
            .values()
            .filter_map(|m| m.holdings.get(token))
            .map(|h| h.shares)
            .sum()
    }

    /// Forgets closed markets where nothing is held.
    pub fn prune(&mut self, now_s: i64) {
        self.markets
            .retain(|_, m| !m.holdings.is_empty() || now_s < m.ends + 600);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn holding(side: Side, shares: f64, mark: f64) -> Holding {
        Holding {
            side,
            shares,
            cost: shares * mark,
            mark,
        }
    }

    fn folder(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("updown-ledger-{name}-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn pairs_are_worth_a_dollar_and_the_rest_its_mark() {
        let mut market = MarketLedger::default();
        market
            .holdings
            .insert("up".into(), holding(Side::Up, 10.0, 0.30));
        market
            .holdings
            .insert("down".into(), holding(Side::Down, 4.0, 0.60));
        assert!((market.value() - (4.0 + 6.0 * 0.30)).abs() < 1e-9);
    }

    #[test]
    fn the_file_is_read_back_and_a_damaged_one_is_an_error() {
        let dir = folder("read");
        let path = dir.join("day.json");
        assert_eq!(Ledger::load(&path).unwrap(), Ledger::default());
        let mut ledger = Ledger {
            day: "2026-01-02".into(),
            spent: 12.5,
            ..Ledger::default()
        };
        ledger.markets.entry("m".into()).or_default().spent = 12.5;
        ledger.save(&path).unwrap();
        assert_eq!(Ledger::load(&path).unwrap(), ledger);
        fs::write(&path, "{\"day\":").unwrap();
        assert!(Ledger::load(&path).is_err());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_new_day_starts_from_zero_but_keeps_what_is_held() {
        let mut ledger = Ledger {
            day: "2026-01-01".into(),
            spent: 50.0,
            paid: 30.0,
            received: 4.0,
            ..Ledger::default()
        };
        ledger
            .markets
            .entry("m".into())
            .or_default()
            .holdings
            .insert("up".into(), holding(Side::Up, 10.0, 0.5));
        ledger.roll("2026-01-01".into(), 0.0);
        assert_eq!(ledger.spent, 50.0);
        ledger.roll("2026-01-02".into(), 2.0);
        assert_eq!(
            (ledger.spent, ledger.paid, ledger.received),
            (2.0, 5.0, 0.0)
        );
        assert_eq!(ledger.loss(), 0.0);
    }

    #[test]
    fn the_day_is_counted_in_universal_time() {
        assert_eq!(day_of(1_767_225_599_000), "2025-12-31");
        assert_eq!(day_of(1_767_225_600_000), "2026-01-01");
    }
}

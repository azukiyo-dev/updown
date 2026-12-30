//! Finding a market and its result on the Gamma API.

use anyhow::{anyhow, Result};
use serde_json::Value;

use crate::json::{number, text};
use crate::Side;

#[derive(Clone, Debug, PartialEq)]
pub struct Market {
    pub slug: String,
    pub asset: String,
    pub minutes: u32,
    /// Seconds since 1970.
    pub start: i64,
    pub up_token: String,
    pub down_token: String,
    /// Needed to split and merge shares.
    pub condition_id: String,
}

impl Market {
    /// Length in seconds.
    pub fn seconds(&self) -> i64 {
        i64::from(self.minutes) * 60
    }

    pub fn end(&self) -> i64 {
        self.start + self.seconds()
    }

    pub fn token(&self, side: Side) -> &str {
        match side {
            Side::Up => &self.up_token,
            Side::Down => &self.down_token,
        }
    }

    pub fn side_of(&self, token: &str) -> Option<Side> {
        Side::BOTH.into_iter().find(|&s| self.token(s) == token)
    }
}

/// Short lowercase names such as `btc` or `eth`.
pub fn is_asset(name: &str) -> bool {
    (2..=10).contains(&name.len())
        && name
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
}

pub fn slug(asset: &str, minutes: u32, start: i64) -> String {
    format!("{asset}-updown-{minutes}m-{start}")
}

/// Start of the market that is open at this time, in seconds.
pub fn window_start(now_s: i64, minutes: u32) -> i64 {
    let length = i64::from(minutes) * 60;
    now_s.div_euclid(length) * length
}

/// A list that the API sends either as a list or as a list written in a text.
fn list(value: &Value) -> Vec<Value> {
    match value {
        Value::Array(items) => items.clone(),
        Value::String(s) => serde_json::from_str(s).unwrap_or_default(),
        _ => Vec::new(),
    }
}

pub fn parse_market(body: &Value, asset: &str, minutes: u32, start: i64) -> Result<Market> {
    let slug = slug(asset, minutes, start);
    let market = body
        .get(0)
        .ok_or_else(|| anyhow!("no market named {slug}"))?;
    let tokens: Vec<String> = list(&market["clobTokenIds"])
        .iter()
        .filter_map(|t| t.as_str().map(String::from))
        .collect();
    // The first token is Up.
    let [up, down] = tokens.as_slice() else {
        return Err(anyhow!("{slug} does not have two tokens"));
    };
    Ok(Market {
        up_token: up.clone(),
        down_token: down.clone(),
        condition_id: text(market, "conditionId").into(),
        asset: asset.into(),
        minutes,
        start,
        slug,
    })
}

/// The winner of a closed market, `None` while it is not decided.
pub fn parse_winner(body: &Value) -> Option<Side> {
    let prices: Vec<f64> = list(&body.get(0)?["outcomePrices"])
        .iter()
        .filter_map(number)
        .collect();
    match prices.as_slice() {
        [up, _] if *up > 0.99 => Some(Side::Up),
        [_, down] if *down > 0.99 => Some(Side::Down),
        _ => None,
    }
}

async fn get(client: &reqwest::Client, gamma: &str, query: &[(&str, &str)]) -> Result<Value> {
    Ok(client
        .get(format!("{gamma}/markets"))
        .query(query)
        .send()
        .await?
        .error_for_status()?
        .json()
        .await?)
}

pub async fn fetch_market(
    client: &reqwest::Client,
    gamma: &str,
    asset: &str,
    minutes: u32,
    start: i64,
) -> Result<Market> {
    let slug = slug(asset, minutes, start);
    let body = get(client, gamma, &[("slug", &slug)]).await?;
    parse_market(&body, asset, minutes, start)
}

pub async fn fetch_winner(
    client: &reqwest::Client,
    gamma: &str,
    slug: &str,
) -> Result<Option<Side>> {
    // Without `closed=true` the API does not return closed markets at all.
    let body = get(client, gamma, &[("slug", slug), ("closed", "true")]).await?;
    Ok(parse_winner(&body))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn the_slug_carries_asset_length_and_start() {
        assert_eq!(slug("eth", 15, 1_800_000_000), "eth-updown-15m-1800000000");
        assert_eq!(window_start(1_800_000_299, 5), 1_800_000_000);
        assert_eq!(window_start(1_800_000_300, 5), 1_800_000_300);
        assert_eq!(window_start(1_800_000_899, 15), 1_800_000_000);
    }

    #[test]
    fn asset_names_are_checked() {
        assert!(is_asset("btc") && is_asset("hype"));
        assert!(!is_asset("BTC") && !is_asset("btc/usd") && !is_asset(""));
    }

    #[test]
    fn the_tokens_are_read_from_text_or_list() {
        let body = json!([{"clobTokenIds": "[\"11\",\"22\"]", "conditionId": "0xab"}]);
        let market = parse_market(&body, "btc", 5, 1_800_000_000).unwrap();
        assert_eq!(market.end(), 1_800_000_300);
        assert_eq!(market.side_of("22"), Some(Side::Down));
        assert_eq!(market.side_of("33"), None);
        assert_eq!(market.condition_id, "0xab");
        let body = json!([{"clobTokenIds": ["11", "22"]}]);
        assert!(parse_market(&body, "btc", 5, 0).is_ok());
    }

    #[test]
    fn a_missing_market_is_an_error() {
        assert!(parse_market(&json!([]), "btc", 5, 0).is_err());
        assert!(parse_market(&json!([{"clobTokenIds": ["1"]}]), "btc", 5, 0).is_err());
    }

    #[test]
    fn the_winner_is_the_outcome_paid_one_dollar() {
        let up = json!([{"outcomePrices": "[\"1\",\"0\"]"}]);
        let down = json!([{"outcomePrices": ["0", "1"]}]);
        let open = json!([{"outcomePrices": "[\"0.6\",\"0.4\"]"}]);
        assert_eq!(parse_winner(&up), Some(Side::Up));
        assert_eq!(parse_winner(&down), Some(Side::Down));
        assert_eq!(parse_winner(&open), None);
        assert_eq!(parse_winner(&json!([])), None);
    }
}

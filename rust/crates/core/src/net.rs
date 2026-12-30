//! Addresses of the services and the HTTP client.

use std::time::Duration;

pub use reqwest::Client as HttpClient;

/// Where each service lives. The defaults are the public addresses.
#[derive(Clone, Debug)]
pub struct Endpoints {
    pub gamma: String,
    pub clob: String,
    pub live_data: String,
    pub binance: String,
}

impl Default for Endpoints {
    fn default() -> Self {
        Self {
            gamma: "https://gamma-api.polymarket.com".into(),
            clob: "wss://ws-subscriptions-clob.polymarket.com/ws/market".into(),
            live_data: "wss://ws-live-data.polymarket.com".into(),
            binance: "wss://data-stream.binance.vision/ws".into(),
        }
    }
}

/// Picks the TLS provider. Needed when another library in the program brings a second one.
/// Calling it again does nothing.
// rustls prefers aws-lc, which needs more build tools than ring.
#[allow(deprecated)]
pub fn init_tls() {
    let _ = rustls::crypto::ring::default_provider().install_default();
}

pub fn http_client() -> anyhow::Result<HttpClient> {
    init_tls();
    Ok(HttpClient::builder()
        .timeout(Duration::from_secs(10))
        .build()?)
}

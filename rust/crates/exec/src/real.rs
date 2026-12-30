//! The real exchange, through the official client. Every call has a time limit, an order
//! is sent once, and no message is shown before it is cleaned of keys and addresses.

use std::str::FromStr;
use std::time::Duration;

use anyhow::{anyhow, Result};
use polymarket_client_sdk_v2::auth::state::Authenticated;
use polymarket_client_sdk_v2::auth::{Credentials, LocalSigner, Normal, Signer, Uuid};
use polymarket_client_sdk_v2::clob::types::request::{
    BalanceAllowanceRequest, CancelMarketOrderRequest, OrdersRequest, TradesRequest,
};
use polymarket_client_sdk_v2::clob::types::{
    Amount, AssetType, OrderStatusType, OrderType, Side as SdkSide, SignatureType, SignedOrder,
    TradeStatusType, TraderSide,
};
use polymarket_client_sdk_v2::clob::{Client, Config};
use polymarket_client_sdk_v2::error::{Error as SdkError, Kind as SdkKind, Status};
use polymarket_client_sdk_v2::types::{Address, Decimal, U256};
use polymarket_client_sdk_v2::POLYGON;
use tokio::time::timeout;
use updown_core::market::Market;
use updown_core::Action;

use crate::exchange::{Account, Cancelled, Exchange, OpenInfo, Placed};
use crate::gate::{Approved, Intent, Kind, Size};
use crate::keys::{Keys, Wallet, API_KEY, FUNDER, PRIVATE_KEY};
use crate::secret::{clean, Secret};
use crate::user::{ours, Maker, Trade};

pub const CLOB_URL: &str = "https://clob.polymarket.com";
pub const USER_URL: &str = "wss://ws-subscriptions-clob.polymarket.com/ws/user";

/// Time limit of a request.
const QUICK: Duration = Duration::from_secs(5);
/// Time limit of an order. Without an answer by then, it counts as sent.
const POST_WAIT: Duration = Duration::from_secs(10);
/// The last page of a long list.
const LAST_PAGE: &str = "LTE=";

/// Answers that mean the order was not accepted. Anything else leaves a doubt.
const REFUSALS: [u16; 6] = [400, 401, 403, 422, 425, 429];

pub struct Real<S: Signer> {
    client: Client<Authenticated<Normal>>,
    signer: S,
    secrets: Vec<Secret>,
    api: crate::keys::ApiKeys,
}

fn signer(keys: &Keys) -> Result<impl Signer + Send + Sync + 'static> {
    // The reason is not passed on: it could quote the key.
    let signer = LocalSigner::from_str(keys.private_key.expose())
        .map_err(|_| anyhow!("{PRIVATE_KEY} is not a private key"))?;
    Ok(signer.with_chain_id(Some(POLYGON)))
}

fn funder(keys: &Keys) -> Result<Option<Address>> {
    keys.funder
        .as_ref()
        .map(|f| Address::from_str(f.expose()).map_err(|_| anyhow!("{FUNDER} is not an address")))
        .transpose()
}

/// The address that holds the money. It is never printed.
pub fn wallet_address(keys: &Keys) -> Result<Secret> {
    let address = match funder(keys)? {
        Some(address) => address,
        None => signer(keys)?.address(),
    };
    Ok(Secret::new(address.to_string()))
}

fn client(host: &str) -> Result<Client> {
    updown_core::net::init_tls();
    Ok(Client::new(host, Config::default())?)
}

/// Signs in. With `rests`, the client keeps sending heartbeats, and the exchange cancels
/// the waiting orders by itself if they stop.
pub async fn connect(
    host: &str,
    keys: &Keys,
    rests: bool,
) -> Result<Real<impl Signer + Send + Sync + 'static>> {
    let signer = signer(keys)?;
    let mut secrets = keys.secrets();
    secrets.push(wallet_address(keys)?);
    let client = client(host)?;
    let mut builder = client.authentication_builder(&signer);
    if let Some(api) = &keys.api {
        let key = Uuid::parse_str(api.key.expose())
            .map_err(|_| anyhow!("{API_KEY} is not an API key"))?;
        builder = builder.credentials(Credentials::new(
            key,
            api.secret.expose().to_string(),
            api.passphrase.expose().to_string(),
        ));
    }
    if let Some(funder) = funder(keys)? {
        builder = builder.funder(funder);
    }
    builder = builder.signature_type(match keys.wallet {
        Wallet::Own => SignatureType::Eoa,
        Wallet::Proxy => SignatureType::Proxy,
        Wallet::Safe => SignatureType::GnosisSafe,
        Wallet::Deposit => SignatureType::Poly1271,
    });
    let shown: Vec<&str> = secrets.iter().map(Secret::expose).collect();
    let mut client = timeout(POST_WAIT, builder.authenticate())
        .await
        .map_err(|_| anyhow!("cannot sign in: no answer in time"))?
        .map_err(|e| anyhow!("cannot sign in: {}", clean(&e.to_string(), &shown)))?;
    if !rests {
        client
            .stop_heartbeats()
            .await
            .map_err(|_| anyhow!("cannot stop the heartbeats"))?;
    }
    let credentials = client.credentials();
    let api = {
        use polymarket_client_sdk_v2::auth::ExposeSecret;
        crate::keys::ApiKeys {
            key: Secret::new(credentials.key().to_string()),
            secret: Secret::new(credentials.secret().expose_secret()),
            passphrase: Secret::new(credentials.passphrase().expose_secret()),
        }
    };
    secrets.extend([api.key.clone(), api.secret.clone(), api.passphrase.clone()]);
    Ok(Real {
        client,
        signer,
        secrets,
        api,
    })
}

/// Asks whether orders are allowed from where the program runs. No key is used.
pub async fn check_location(host: &str, geoblock_host: Option<&str>) -> Result<()> {
    updown_core::net::init_tls();
    let config = match geoblock_host {
        Some(url) => Config::builder().geoblock_host(url).build(),
        None => Config::default(),
    };
    let client = Client::new(host, config)?;
    // The answer holds the address of this computer: none of it is shown.
    match timeout(QUICK, client.check_geoblock()).await {
        Ok(Ok(answer)) if !answer.blocked => Ok(()),
        Ok(Ok(_)) => Err(anyhow!(
            "the exchange does not allow trading from here, so the program stops"
        )),
        _ => Err(anyhow!(
            "cannot check whether trading is allowed from here, so the program stops"
        )),
    }
}

fn token_id(token: &str) -> Result<U256, String> {
    U256::from_str(token).map_err(|_| "unexpected token id".to_string())
}

/// Sizes and amounts have two decimals at most; rounded down, never up.
fn two_decimals(value: f64) -> Decimal {
    Decimal::new((value * 100.0 + 1e-6).floor() as i64, 2)
}

fn num(value: Decimal) -> f64 {
    f64::try_from(value).unwrap_or(0.0)
}

fn action(side: SdkSide) -> Option<Action> {
    match side {
        SdkSide::Buy => Some(Action::Buy),
        SdkSide::Sell => Some(Action::Sell),
        _ => None,
    }
}

impl<S: Signer + Send + Sync + 'static> Real<S> {
    pub fn api_keys(&self) -> crate::keys::ApiKeys {
        self.api.clone()
    }

    fn text(&self, error: &SdkError) -> String {
        let secrets: Vec<&str> = self.secrets.iter().map(Secret::expose).collect();
        clean(&error.to_string(), &secrets)
    }

    async fn build(&self, intent: &Intent) -> Result<SignedOrder, String> {
        let token = token_id(&intent.token)?;
        let side = match intent.action {
            Action::Buy => SdkSide::Buy,
            Action::Sell => SdkSide::Sell,
        };
        let price = Decimal::new(intent.cents, 2);
        let order = match (intent.kind, intent.size) {
            (Kind::Rest, Size::Shares(shares)) => {
                self.client
                    .limit_order()
                    .token_id(token)
                    .side(side)
                    .price(price)
                    .size(two_decimals(shares))
                    .order_type(OrderType::GTC)
                    .post_only(true)
                    .build()
                    .await
            }
            (Kind::Take, size) => {
                let amount = match size {
                    Size::Dollars(dollars) => Amount::usdc(two_decimals(dollars)),
                    Size::Shares(shares) => Amount::shares(two_decimals(shares)),
                }
                .map_err(|e| self.text(&e))?;
                self.client
                    .market_order()
                    .token_id(token)
                    .side(side)
                    .amount(amount)
                    .price(price)
                    .order_type(OrderType::FAK)
                    .build()
                    .await
            }
            (Kind::Rest, Size::Dollars(_)) => return Err("a waiting order needs shares".into()),
        }
        .map_err(|e| self.text(&e))?;
        self.client
            .sign(&self.signer, order)
            .await
            .map_err(|e| self.text(&e))
    }

    /// Sends an order, once.
    async fn post(&self, intent: &Intent, order: SignedOrder) -> Placed {
        let response = match timeout(POST_WAIT, self.client.post_order(order)).await {
            Err(_) => return Placed::Unknown("no answer in time".into()),
            Ok(Err(e)) => {
                let refused = match e.kind() {
                    SdkKind::Status => e
                        .downcast_ref::<Status>()
                        .is_some_and(|s| REFUSALS.contains(&s.status_code.as_u16())),
                    // Found wrong before anything was sent.
                    SdkKind::Validation => true,
                    _ => false,
                };
                return if refused {
                    Placed::Refused(self.text(&e))
                } else {
                    Placed::Unknown(self.text(&e))
                };
            }
            Ok(Ok(response)) => response,
        };
        let secrets: Vec<&str> = self.secrets.iter().map(Secret::expose).collect();
        let message = clean(&response.error_msg.unwrap_or_default(), &secrets);
        if response.order_id.is_empty() {
            return if response.success {
                Placed::Unknown("an answer without an order id".into())
            } else {
                Placed::Refused(message)
            };
        }
        if !response.success {
            return Placed::Unknown(message);
        }
        // Accepted but not matched yet: what it trades is not known.
        let held = matches!(
            response.status,
            OrderStatusType::Delayed | OrderStatusType::Unmatched
        );
        if held && intent.kind == Kind::Take {
            return Placed::Unknown("the order is not matched yet".into());
        }
        let (making, taking) = (num(response.making_amount), num(response.taking_amount));
        let (shares, money) = match (&response.status, intent.action) {
            (OrderStatusType::Live, _) => (0.0, 0.0),
            (_, Action::Buy) => (taking, making),
            (_, Action::Sell) => (making, taking),
        };
        Placed::Accepted {
            id: response.order_id,
            shares,
            money,
        }
    }

    async fn open_orders(&self, asset: U256) -> Result<Vec<OpenInfo>, String> {
        let request = OrdersRequest::builder().asset_id(asset).build();
        let mut open = Vec::new();
        let mut cursor = None;
        loop {
            let page = timeout(QUICK, self.client.orders(&request, cursor))
                .await
                .map_err(|_| "no answer in time".to_string())?
                .map_err(|e| self.text(&e))?;
            open.extend(page.data.into_iter().filter_map(|o| {
                Some(OpenInfo {
                    token: o.asset_id.to_string(),
                    action: action(o.side)?,
                    cents: (num(o.price) * 100.0).round() as i64,
                    shares: num(o.original_size),
                    matched: num(o.size_matched),
                    id: o.id,
                })
            }));
            if page.next_cursor.is_empty() || page.next_cursor == LAST_PAGE {
                return Ok(open);
            }
            cursor = Some(page.next_cursor);
        }
    }

    async fn trades(&self, asset: U256, since_ms: i64) -> Result<Vec<Trade>, String> {
        let request = TradesRequest::builder()
            .asset_id(asset)
            .after(since_ms / 1000)
            .build();
        let mut trades = Vec::new();
        let mut cursor = None;
        loop {
            let page = timeout(QUICK, self.client.trades(&request, cursor))
                .await
                .map_err(|_| "no answer in time".to_string())?
                .map_err(|e| self.text(&e))?;
            trades.extend(page.data.into_iter().filter_map(|t| {
                let makers = t
                    .maker_orders
                    .into_iter()
                    .map(|m| Maker {
                        owner: m.owner.to_string(),
                        token: m.asset_id.to_string(),
                        action: action(m.side),
                        price: num(m.price),
                        shares: num(m.matched_amount),
                        order: m.order_id,
                    })
                    .collect();
                Some(Trade {
                    token: t.asset_id.to_string(),
                    action: action(t.side)?,
                    price: num(t.price),
                    shares: num(t.size),
                    time_ms: t.match_time.timestamp_millis(),
                    failed: matches!(t.status, TradeStatusType::Failed),
                    took: matches!(t.trader_side, TraderSide::Taker),
                    taker_order: t.taker_order_id,
                    id: t.id,
                    makers,
                })
            }));
            if page.next_cursor.is_empty() || page.next_cursor == LAST_PAGE {
                return Ok(trades);
            }
            cursor = Some(page.next_cursor);
        }
    }
}

impl<S: Signer + Send + Sync + 'static> Exchange for Real<S> {
    async fn place(&self, order: Approved) -> Placed {
        let intent = order.intent();
        match timeout(QUICK, self.build(intent)).await {
            // Nothing was sent.
            Err(_) => Placed::Refused("the order could not be prepared in time".into()),
            Ok(Err(reason)) => Placed::Refused(reason),
            Ok(Ok(signed)) => self.post(intent, signed).await,
        }
    }

    async fn cancel(&self, ids: Vec<String>) -> Result<Cancelled, String> {
        let refs: Vec<&str> = ids.iter().map(String::as_str).collect();
        let answer = timeout(QUICK, self.client.cancel_orders(&refs))
            .await
            .map_err(|_| "no answer in time".to_string())?
            .map_err(|e| self.text(&e))?;
        Ok(Cancelled {
            done: answer.canceled,
            failed: answer.not_canceled.into_keys().collect(),
        })
    }

    async fn cancel_token(&self, token: String) -> Result<(), String> {
        let request = CancelMarketOrderRequest::builder()
            .asset_id(token_id(&token)?)
            .build();
        let answer = timeout(QUICK, self.client.cancel_market_orders(&request))
            .await
            .map_err(|_| "no answer in time".to_string())?
            .map_err(|e| self.text(&e))?;
        match answer.not_canceled.len() {
            0 => Ok(()),
            n => Err(format!("{n} orders were not cancelled")),
        }
    }

    async fn account(
        &self,
        tokens: Vec<String>,
        ids: Vec<String>,
        since_ms: i64,
    ) -> Result<Account, String> {
        let mut account = Account::default();
        let key = self.api.key.expose();
        for token in &tokens {
            let asset = token_id(token)?;
            account.open.extend(self.open_orders(asset).await?);
            for trade in self.trades(asset, since_ms).await? {
                account.executions.extend(ours(&trade, key));
            }
        }
        for id in ids {
            if account.open.iter().any(|o| o.id == id) {
                continue;
            }
            // It no longer waits. How much of it traded may not be told any more, then
            // the trades above are what counts.
            let matched = match timeout(QUICK, self.client.order(&id)).await {
                Ok(Ok(order)) => num(order.size_matched),
                _ => 0.0,
            };
            account.closed.push((id, matched));
        }
        Ok(account)
    }

    async fn holdings(&self, token: String) -> Result<f64, String> {
        let request = BalanceAllowanceRequest::builder()
            .asset_type(AssetType::Conditional)
            .token_id(token_id(&token)?)
            .build();
        let answer = timeout(QUICK, self.client.balance_allowance(request))
            .await
            .map_err(|_| "no answer in time".to_string())?
            .map_err(|e| self.text(&e))?;
        // The balance is in millionths of a share.
        Ok(num(answer.balance) / 1e6)
    }

    /// Fetches what signing needs ahead of the first order of a market.
    fn prepare(&self, market: &Market) {
        let client = self.client.clone();
        let tokens = [market.up_token.clone(), market.down_token.clone()];
        tokio::spawn(async move {
            for token in tokens.iter().filter_map(|t| token_id(t).ok()) {
                let _ = client.tick_size(token).await;
                let _ = client.neg_risk(token).await;
            }
        });
    }
}

#[cfg(test)]
mod tests;

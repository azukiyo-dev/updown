//! The keys, read from environment variables and nowhere else.

use anyhow::{bail, Result};

use crate::Secret;

pub const PRIVATE_KEY: &str = "UPDOWN_PRIVATE_KEY";
pub const FUNDER: &str = "UPDOWN_WALLET";
pub const SIGNATURE_TYPE: &str = "UPDOWN_SIGNATURE";
pub const API_KEY: &str = "UPDOWN_API_KEY";
pub const API_SECRET: &str = "UPDOWN_API_SECRET";
pub const API_PASSPHRASE: &str = "UPDOWN_API_PASSPHRASE";

/// What kind of wallet holds the money.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Wallet {
    /// The private key's own address.
    Own,
    Proxy,
    Safe,
    Deposit,
}

#[derive(Clone, Debug)]
pub struct ApiKeys {
    pub key: Secret,
    pub secret: Secret,
    pub passphrase: Secret,
}

#[derive(Clone, Debug)]
pub struct Keys {
    pub private_key: Secret,
    /// Address of the wallet that holds the money, when it is not the key's own.
    pub funder: Option<Secret>,
    pub wallet: Wallet,
    /// Made by the exchange from the private key when not given.
    pub api: Option<ApiKeys>,
}

impl Keys {
    pub fn from_env() -> Result<Keys> {
        Keys::read(|name| std::env::var(name).ok())
    }

    /// Error messages name variables, never their values.
    pub fn read(get: impl Fn(&str) -> Option<String>) -> Result<Keys> {
        let get = |name: &str| {
            get(name)
                .map(|v| v.trim().to_string())
                .filter(|v| !v.is_empty())
        };
        let Some(private_key) = get(PRIVATE_KEY) else {
            bail!("set {PRIVATE_KEY} to trade with real money");
        };
        let funder = get(FUNDER).map(Secret::new);
        let wallet = match get(SIGNATURE_TYPE).as_deref() {
            None if funder.is_some() => Wallet::Deposit,
            None => Wallet::Own,
            Some("eoa" | "0") => Wallet::Own,
            Some("proxy" | "1") => Wallet::Proxy,
            Some("safe" | "2") => Wallet::Safe,
            Some("deposit" | "3") => Wallet::Deposit,
            Some(_) => bail!("{SIGNATURE_TYPE} must be eoa, proxy, safe or deposit"),
        };
        if wallet == Wallet::Own && funder.is_some() {
            bail!("{FUNDER} cannot be used with the eoa signature type");
        }
        if wallet != Wallet::Own && funder.is_none() {
            bail!("set {FUNDER} for this signature type");
        }
        let api = match (get(API_KEY), get(API_SECRET), get(API_PASSPHRASE)) {
            (Some(key), Some(secret), Some(passphrase)) => Some(ApiKeys {
                key: Secret::new(key),
                secret: Secret::new(secret),
                passphrase: Secret::new(passphrase),
            }),
            (None, None, None) => None,
            _ => bail!("set all of {API_KEY}, {API_SECRET} and {API_PASSPHRASE}, or none"),
        };
        Ok(Keys {
            private_key: Secret::new(private_key),
            funder,
            wallet,
            api,
        })
    }

    /// Every value that must never be shown.
    pub fn secrets(&self) -> Vec<Secret> {
        let mut all = vec![self.private_key.clone()];
        all.extend(self.funder.clone());
        if let Some(api) = &self.api {
            all.extend([api.key.clone(), api.secret.clone(), api.passphrase.clone()]);
        }
        all
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KEY: &str = "0xabababababababababababababababababababababababababababababababab";

    fn read(pairs: &[(&str, &str)]) -> Result<Keys> {
        Keys::read(|name| {
            pairs
                .iter()
                .find(|(n, _)| *n == name)
                .map(|(_, v)| v.to_string())
        })
    }

    #[test]
    fn no_secret_appears_in_the_debug_form() {
        let keys = read(&[
            (PRIVATE_KEY, KEY),
            (FUNDER, "0x52908400098527886E0F7030069857D2E4169EE7"),
            (API_KEY, "api-key-value"),
            (API_SECRET, "api-secret-value"),
            (API_PASSPHRASE, "api-pass-value"),
        ])
        .unwrap();
        let shown = format!("{keys:?} {keys:#?}");
        for secret in keys.secrets() {
            assert!(!shown.contains(secret.expose()));
        }
        assert_eq!(keys.secrets().len(), 5);
        assert_eq!(keys.wallet, Wallet::Deposit);
    }

    #[test]
    fn errors_name_the_variable_and_not_the_value() {
        for pairs in [
            vec![],
            vec![(PRIVATE_KEY, KEY), (SIGNATURE_TYPE, "private-looking-text")],
            vec![(PRIVATE_KEY, KEY), (API_KEY, "api-key-value")],
            vec![(PRIVATE_KEY, KEY), (SIGNATURE_TYPE, "proxy")],
        ] {
            let message = format!("{:#}", read(&pairs).unwrap_err());
            assert!(message.contains("UPDOWN_"), "{message}");
            for (_, value) in pairs.iter().filter(|(_, v)| v.len() > 8) {
                assert!(!message.contains(value), "{message}");
            }
        }
    }

    #[test]
    fn without_a_funder_the_key_holds_the_money() {
        assert_eq!(read(&[(PRIVATE_KEY, KEY)]).unwrap().wallet, Wallet::Own);
    }
}

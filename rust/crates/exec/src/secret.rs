//! Keys never appear in anything that is printed or written.

use std::fmt;

/// A text that must not be shown. Its `Debug` form is `***`.
#[derive(Clone)]
pub struct Secret(String);

impl Secret {
    pub fn new(text: impl Into<String>) -> Secret {
        Secret(text.into())
    }

    pub fn expose(&self) -> &str {
        &self.0
    }
}

impl fmt::Debug for Secret {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("***")
    }
}

/// A run of this many letters and digits can be a key, an address or a signature.
const LONG: usize = 32;
const LONGEST_MESSAGE: usize = 200;

/// Makes a message from another library safe to show: removes the given secrets and
/// anything that looks like a key, an address or an id.
pub fn clean(message: &str, secrets: &[&str]) -> String {
    let mut text = message.to_string();
    for secret in secrets.iter().filter(|s| s.len() >= 4) {
        text = text.replace(secret, "***");
    }
    let part_of_key = |c: char| c.is_ascii_alphanumeric() || "-_+/=".contains(c);
    let mut out = String::new();
    let mut word = String::new();
    for c in text.chars().chain(std::iter::once('\n')) {
        if part_of_key(c) {
            word.push(c);
            continue;
        }
        // A path of the service is long but has short pieces.
        let longest = word.split('/').map(str::len).max().unwrap_or(0);
        out.push_str(if longest >= LONG { "***" } else { &word });
        word.clear();
        out.push(c);
    }
    out.pop();
    out.chars().take(LONGEST_MESSAGE).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_debug_form_hides_the_text() {
        let secret = Secret::new("hunter2hunter2");
        assert_eq!(format!("{secret:?}"), "***");
        assert_eq!(format!("{:?}", Some(&secret)), "Some(***)");
    }

    #[test]
    fn a_message_loses_secrets_addresses_and_ids() {
        let key = "0xabababababababababababababababababababababababababababababababab";
        let address = "0x52908400098527886E0F7030069857D2E4169EE7";
        let message = format!(
            "error(400) calling /data/orders with owner 123e4567-e89b-12d3-a456-426614174000 \
             {key} {address} pass=shortpass"
        );
        let shown = clean(&message, &["shortpass"]);
        for hidden in [key, address, "123e4567", "shortpass"] {
            assert!(!shown.contains(hidden), "{shown}");
        }
        assert!(shown.starts_with("error(400) calling /data/orders"));
    }
}

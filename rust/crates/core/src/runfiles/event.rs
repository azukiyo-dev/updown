use serde::Serialize;

use crate::{Action, Side};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum EventKind {
    Order,
    Fill,
    Cancel,
    Refused,
    Settled,
    Stopped,
    Note,
}

/// One line of `events.jsonl`. A field that does not apply is left out.
#[derive(Clone, Debug, Serialize)]
pub struct Event {
    pub time: i64,
    pub strategy: Option<String>,
    pub market: Option<String>,
    pub kind: EventKind,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub side: Option<Side>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub action: Option<Action>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub price: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shares: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fee: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub profit: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub delay: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
}

impl Event {
    pub fn new(time: i64, kind: EventKind) -> Event {
        Event {
            time,
            kind,
            strategy: None,
            market: None,
            side: None,
            action: None,
            price: None,
            shares: None,
            fee: None,
            profit: None,
            delay: None,
            text: None,
        }
    }

    pub fn text(mut self, text: impl Into<String>) -> Event {
        self.text = Some(text.into());
        self
    }
}

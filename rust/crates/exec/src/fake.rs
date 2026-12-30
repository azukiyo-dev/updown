//! A scripted exchange for tests: it records what it is asked and never uses the network.

use std::collections::{HashMap, VecDeque};
use std::sync::{Arc, Mutex, MutexGuard};

use crate::exchange::{Account, Cancelled, Exchange, OpenInfo, Placed};
use crate::gate::{Approved, Intent, Kind, Size};

#[derive(Default)]
pub struct Script {
    /// Every order received, in order.
    pub sent: Vec<Intent>,
    /// Answers to the next orders. Without one, an order is accepted.
    pub answers: VecDeque<Placed>,
    /// Every cancellation received.
    pub cancels: Vec<Vec<String>>,
    pub token_cancels: Vec<String>,
    /// This many cancellations fail.
    pub broken_cancels: usize,
    /// The orders that wait on the exchange.
    pub open: Vec<OpenInfo>,
    /// Answers to the next questions about the account. Without one, `open` is listed.
    pub accounts: VecDeque<Result<Account, String>>,
    pub account_questions: usize,
    /// Shares in the wallet, by token.
    pub wallet: HashMap<String, f64>,
}

#[derive(Clone, Default)]
pub struct Fake(Arc<Mutex<Script>>);

impl Fake {
    pub fn script(&self) -> MutexGuard<'_, Script> {
        self.0.lock().unwrap_or_else(|e| e.into_inner())
    }
}

impl Exchange for Fake {
    async fn place(&self, order: Approved) -> Placed {
        let mut script = self.script();
        let intent = order.intent().clone();
        script.sent.push(intent.clone());
        let id = format!("order-{}", script.sent.len());
        let answer = script.answers.pop_front().unwrap_or(Placed::Accepted {
            id,
            shares: 0.0,
            money: 0.0,
        });
        if let (Placed::Accepted { id, .. }, Kind::Rest, Size::Shares(shares)) =
            (&answer, intent.kind, intent.size)
        {
            script.open.push(OpenInfo {
                id: id.clone(),
                token: intent.token,
                action: intent.action,
                cents: intent.cents,
                shares,
                matched: 0.0,
            });
        }
        answer
    }

    async fn cancel(&self, ids: Vec<String>) -> Result<Cancelled, String> {
        let mut script = self.script();
        script.cancels.push(ids.clone());
        if script.broken_cancels > 0 {
            script.broken_cancels -= 1;
            return Err("the connection was cancelled".into());
        }
        script.open.retain(|o| !ids.contains(&o.id));
        Ok(Cancelled {
            done: ids,
            failed: Vec::new(),
        })
    }

    async fn cancel_token(&self, token: String) -> Result<(), String> {
        let mut script = self.script();
        script.token_cancels.push(token.clone());
        script.open.retain(|o| o.token != token);
        Ok(())
    }

    async fn account(
        &self,
        _tokens: Vec<String>,
        ids: Vec<String>,
        _since_ms: i64,
    ) -> Result<Account, String> {
        let mut script = self.script();
        script.account_questions += 1;
        if let Some(account) = script.accounts.pop_front() {
            return account;
        }
        let open = script.open.clone();
        let closed = ids
            .into_iter()
            .filter(|id| !open.iter().any(|o| o.id == *id))
            .map(|id| (id, 0.0))
            .collect();
        Ok(Account {
            open,
            closed,
            executions: Vec::new(),
        })
    }

    async fn holdings(&self, token: String) -> Result<f64, String> {
        Ok(self.script().wallet.get(&token).copied().unwrap_or(0.0))
    }
}

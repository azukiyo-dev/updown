//! Leaving: cancel everything and wait until the exchange confirms it.

use std::time::Duration;

use tokio::sync::mpsc::UnboundedReceiver;
use tokio::time::{sleep, timeout, Instant};
use updown_core::clock::now_ms;

use super::{Engine, Reply};
use crate::desk::State;
use crate::exchange::Exchange;
use crate::strategy::Strategy;

/// Longest time spent waiting for confirmations.
const STOP_WAIT: Duration = Duration::from_secs(20);
const STEP: Duration = Duration::from_millis(200);
const REQUEST_WAIT: Duration = Duration::from_secs(5);
const TRIES: u32 = 3;

impl<S: Strategy, X: Exchange> Engine<S, X> {
    /// Nothing is sent after this. Returns false when it cannot be sure that no order
    /// is left on the exchange.
    pub async fn stop(&mut self, replies: &mut UnboundedReceiver<Reply>) -> bool {
        self.desk.gate.stop();
        self.halted.get_or_insert("stopped");
        self.pending = Default::default();
        self.drop_wanted_split();

        let (started, started_ms) = (Instant::now(), now_ms());
        let now = || started_ms + started.elapsed().as_millis() as i64;
        // Orders whose answer is on its way are cancelled as soon as it arrives.
        loop {
            self.cancel_where(now(), |_| true);
            let busy = self.desk.orders().any(|o| o.state != State::Unknown);
            if (!busy && self.in_flight == 0) || started.elapsed() >= STOP_WAIT {
                break;
            }
            match timeout(STEP, replies.recv()).await {
                Ok(Some(reply)) => self.reply(reply, now()),
                Ok(None) => break,
                Err(_) => {}
            }
        }
        let mut sure = self.desk.orders().all(|o| o.state == State::Unknown);
        if self.strategy.rests() {
            sure &= self.cancel_markets().await;
        }
        self.last_look(now()).await;
        self.note_unfinished(now());
        self.desk.gate.save();
        sure
    }

    /// Cancels by token, which also reaches orders whose answer never came.
    async fn cancel_markets(&mut self) -> bool {
        let mut tokens: Vec<String> = self.desk.orders().map(|o| o.intent.token.clone()).collect();
        if let Some(market) = &self.market {
            tokens.extend([market.up_token.clone(), market.down_token.clone()]);
        }
        tokens.sort();
        tokens.dedup();
        let mut all = true;
        for token in tokens {
            let mut done = false;
            for attempt in 0..TRIES {
                let request = self.exchange.cancel_token(token.clone());
                if matches!(timeout(REQUEST_WAIT, request).await, Ok(Ok(()))) {
                    done = true;
                    break;
                }
                if attempt + 1 < TRIES {
                    sleep(Duration::from_secs(1)).await;
                }
            }
            all &= done;
        }
        all
    }

    /// Records the trades that happened while stopping.
    async fn last_look(&mut self, now_ms: i64) {
        if self.config.sync_every_ms.is_none() {
            return;
        }
        let (tokens, ids, since) = self.account_question(now_ms);
        let request = self.exchange.account(tokens, ids, since);
        if let Ok(Ok(account)) = timeout(REQUEST_WAIT, request).await {
            self.desk.synced(now_ms, account, now_ms);
        }
    }
}

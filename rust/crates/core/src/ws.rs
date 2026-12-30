//! A websocket that pings, reconnects with a growing delay and drops a silent connection.

use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use tokio::io::{AsyncRead, AsyncWrite};
use tokio::time::Instant;
use tokio_tungstenite::{connect_async, tungstenite::Message, WebSocketStream};

pub struct Feed {
    /// Shown in front of error messages.
    pub name: &'static str,
    pub url: String,
    /// Sent one by one after each connection.
    pub subscribe: Vec<String>,
    /// A text to send as ping, or `None` for a websocket ping frame.
    pub ping_text: Option<&'static str>,
    pub ping_every: Duration,
    /// A connection that sends no data for this long is dropped.
    pub silence: Duration,
}

pub enum Signal<'a> {
    Text(&'a str),
    /// The connection dropped. Whatever it was keeping up to date is now stale.
    Lost,
}

/// 0.8 s, then twice as long each time, at most 20 s. Hammering a service gets a client blocked.
pub fn backoff(failures: u32) -> Duration {
    Duration::from_millis((800u64 << failures.min(5)).min(20_000))
}

/// Runs until `on` returns false.
pub async fn run(feed: Feed, mut on: impl FnMut(Signal) -> bool) {
    crate::net::init_tls();
    let mut failures = 0;
    loop {
        match connect_async(feed.url.as_str()).await {
            Ok((socket, _)) => {
                if !listen(&feed, socket, &mut failures, &mut on).await || !on(Signal::Lost) {
                    return;
                }
                eprintln!("[{}] connection lost, reconnecting", feed.name);
            }
            Err(e) => eprintln!("[{}] cannot connect: {e}", feed.name),
        }
        tokio::time::sleep(backoff(failures)).await;
        failures = failures.saturating_add(1);
    }
}

/// Reads one connection. Returns false when `on` asked to stop.
async fn listen<S>(
    feed: &Feed,
    socket: WebSocketStream<S>,
    failures: &mut u32,
    on: &mut impl FnMut(Signal) -> bool,
) -> bool
where
    S: AsyncRead + AsyncWrite + Unpin,
{
    let (mut write, mut read) = socket.split();
    for message in &feed.subscribe {
        if write.send(Message::Text(message.clone())).await.is_err() {
            return true;
        }
    }
    let mut ping = tokio::time::interval(feed.ping_every);
    let mut last_data = Instant::now();
    loop {
        tokio::select! {
            _ = ping.tick() => {
                if last_data.elapsed() > feed.silence {
                    return true;
                }
                let message = match feed.ping_text {
                    Some(text) => Message::Text(text.into()),
                    None => Message::Ping(Vec::new()),
                };
                if write.send(message).await.is_err() {
                    return true;
                }
            }
            message = read.next() => match message {
                Some(Ok(Message::Text(text))) => {
                    // A pong shows that the socket is alive, not that the subscription works.
                    if text != "PONG" {
                        last_data = Instant::now();
                        *failures = 0;
                        if !on(Signal::Text(&text)) {
                            return false;
                        }
                    }
                }
                Some(Ok(Message::Ping(payload))) => {
                    let _ = write.send(Message::Pong(payload)).await;
                }
                Some(Ok(Message::Close(_))) | Some(Err(_)) | None => return true,
                Some(Ok(_)) => {}
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::backoff;

    #[test]
    fn the_delay_doubles_and_stops_at_twenty_seconds() {
        let delays: Vec<u128> = (0..7).map(|n| backoff(n).as_millis()).collect();
        assert_eq!(delays, [800, 1600, 3200, 6400, 12800, 20000, 20000]);
    }
}

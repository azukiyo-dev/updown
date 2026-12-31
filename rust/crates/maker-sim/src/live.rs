//! Connects the engine to the public feeds. Nothing is signed and nothing is sent.

use std::time::Duration;

use tokio::sync::mpsc::{unbounded_channel, UnboundedSender};
use tokio::time::{interval, sleep, MissedTickBehavior};
use updown_core::clock::now_ms;
use updown_core::market::{fetch_market, fetch_winner, window_start};
use updown_core::net::{http_client, Endpoints, HttpClient};
use updown_core::runfiles::Status;
use updown_core::{binance, clob, oracle};

use crate::cli::Args;
use crate::recorder::Recorder;
use crate::session::Session;
use crate::sim::{Engine, Input, Settings, TICK_MS};
use crate::strategy;

pub async fn run(args: Args) -> anyhow::Result<()> {
    let strategies = strategy::select(&args.strategies).map_err(anyhow::Error::msg)?;
    let endpoints = args.endpoints();
    let client = http_client()?;
    let mut recorder = Recorder::create(&args.runs_dir, now_ms())?;
    let settings = Settings {
        asset: args.asset.clone(),
        minutes: args.minutes,
        cash: args.cash,
        log_orders: args.log_orders,
    };
    println!(
        "{} strategies on {} {} minute markets. No order is sent.",
        strategies.len(),
        args.asset,
        args.minutes
    );
    println!("Writing to {}", recorder.dir().display());
    println!("Stop with Ctrl+C, or create a file named `stop` in that folder.");
    let engine = Engine::new(settings, strategies);
    let mut session = Session::new(engine, args.tape.as_deref())?;

    let (inputs, mut received) = unbounded_channel();
    let sender = inputs.clone();
    tokio::spawn(oracle::run(
        endpoints.live_data.clone(),
        args.asset.clone(),
        move |message| sender.send(Input::Oracle(message)).is_ok(),
    ));
    let sender = inputs.clone();
    tokio::spawn(binance::run(
        endpoints.binance.clone(),
        args.asset.clone(),
        move |price| sender.send(Input::Binance(price)).is_ok(),
    ));
    tokio::spawn(follow_markets(
        client.clone(),
        endpoints.clone(),
        args.asset.clone(),
        args.minutes,
        inputs.clone(),
    ));

    let mut tick = interval(Duration::from_millis(TICK_MS as u64));
    tick.set_missed_tick_behavior(MissedTickBehavior::Delay);
    let mut second = interval(Duration::from_secs(1));
    let mut results = interval(Duration::from_secs(10));
    let interrupt = tokio::signal::ctrl_c();
    tokio::pin!(interrupt);
    let reason = loop {
        tokio::select! {
            _ = &mut interrupt => break "Ctrl+C",
            Some(input) = received.recv() => session.handle(now_ms(), input),
            _ = tick.tick() => session.handle(now_ms(), Input::Tick),
            _ = second.tick() => {
                session.flush();
                recorder.record(&mut session.engine, Status::Running, None);
                if recorder.stop_requested() {
                    break "stop file";
                }
            }
            _ = results.tick() => {
                let slugs = session.engine.awaiting_result();
                let (client, gamma) = (client.clone(), endpoints.gamma.clone());
                let sender = inputs.clone();
                tokio::spawn(async move {
                    for slug in slugs {
                        match fetch_winner(&client, &gamma, &slug).await {
                            Ok(Some(side)) => {
                                let _ = sender.send(Input::Winner { slug, side });
                            }
                            Ok(None) => {}
                            Err(e) => eprintln!("[result] {slug}: {e}"),
                        }
                    }
                });
            }
        }
    };

    session.stop(now_ms(), reason);
    recorder.record(&mut session.engine, Status::Stopped, Some(reason));
    println!("Stopped ({reason}).");
    Ok(())
}

/// Sends each new market to the engine and follows its books.
async fn follow_markets(
    client: HttpClient,
    endpoints: Endpoints,
    asset: String,
    minutes: u32,
    inputs: UnboundedSender<Input>,
) {
    let mut books: Option<tokio::task::JoinHandle<()>> = None;
    let mut current = None;
    loop {
        let start = window_start(now_ms() / 1000, minutes);
        if current != Some(start) {
            match fetch_market(&client, &endpoints.gamma, &asset, minutes, start).await {
                Ok(market) => {
                    if let Some(task) = books.take() {
                        task.abort();
                    }
                    let tokens = vec![market.up_token.clone(), market.down_token.clone()];
                    if inputs.send(Input::Market(market)).is_err() {
                        return;
                    }
                    let sender = inputs.clone();
                    books = Some(tokio::spawn(clob::run(
                        endpoints.clob.clone(),
                        tokens,
                        move |message| sender.send(Input::Book(message)).is_ok(),
                    )));
                    current = Some(start);
                }
                Err(e) => {
                    eprintln!("[market] {e}");
                    sleep(Duration::from_secs(2)).await;
                }
            }
        }
        sleep(Duration::from_millis(200)).await;
    }
}

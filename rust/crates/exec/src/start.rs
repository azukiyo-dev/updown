//! Starting a program: the options every bot has, and what real mode checks before the
//! first order.

use std::io::{BufRead, IsTerminal, Write};
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use anyhow::{bail, Context, Result};
use clap::Args;
use tokio::sync::mpsc::{unbounded_channel, UnboundedSender};
use tokio::task::JoinHandle;
use updown_core::clock::now_ms;
use updown_core::market::{fetch_market, window_start, Market};
use updown_core::net::{http_client, Endpoints};
use updown_core::runfiles::Run;

use crate::engine::{Config, Engine};
use crate::exchange::Exchange;
use crate::feeds::{follow_markets, look_up_results, Inputs};
use crate::gate::{Gate, Limits};
use crate::keys::Keys;
use crate::ledger::{day_of, Ledger};
use crate::pairs::{Pairs, Splitting};
use crate::paper::Paper;
use crate::runner::{stop_signal, Outcome, Running};
use crate::strategy::{Input, Strategy};
use crate::{real, user};

mod lock;

pub use lock::{lock, state_dir, wallet_id, Lock};

/// What a person types to start trading with real money.
pub const PHRASE: &str = "trade real money";
/// How often a real run asks the exchange about its orders.
const SYNC_MS: i64 = 3_000;
const MINUTES: u32 = 5;

/// The options every bot has.
#[derive(Args, Clone, Debug)]
pub struct Options {
    /// Send real orders with real money. Without it, everything is simulated
    #[arg(long)]
    pub real: bool,

    /// Largest order, in dollars. Required with --real
    #[arg(long, value_parser = dollars)]
    pub max_order: Option<f64>,

    /// Most spent in one market, in dollars. Required with --real
    #[arg(long, value_parser = dollars)]
    pub max_market: Option<f64>,

    /// Most spent in one day, in dollars. Required with --real
    #[arg(long, value_parser = dollars)]
    pub max_day: Option<f64>,

    /// Loss in one day that stops the program, in dollars. Required with --real
    #[arg(long, value_parser = dollars)]
    pub max_loss: Option<f64>,

    /// Folder where each run writes its files
    #[arg(long, default_value = "data/runs")]
    pub runs_dir: PathBuf,

    // For trying the program against a local server. Not allowed with --real.
    #[arg(long, hide = true, conflicts_with = "real")]
    pub gamma_url: Option<String>,
    #[arg(long, hide = true, conflicts_with = "real")]
    pub clob_url: Option<String>,
    #[arg(long, hide = true, conflicts_with = "real")]
    pub live_data_url: Option<String>,
    #[arg(long, hide = true, conflicts_with = "real")]
    pub binance_url: Option<String>,
}

fn dollars(value: &str) -> Result<f64, String> {
    value
        .parse()
        .ok()
        .filter(|d: &f64| d.is_finite() && *d > 0.0)
        .ok_or_else(|| "use a positive number of dollars".into())
}

impl Options {
    pub fn limits(&self) -> Limits {
        Limits {
            max_order: self.max_order,
            max_market: self.max_market,
            max_day: self.max_day,
            max_loss: self.max_loss,
        }
    }

    pub fn check(&self) -> Result<()> {
        if self.real && !self.limits().complete() {
            bail!("--real needs --max-order, --max-market, --max-day and --max-loss");
        }
        Ok(())
    }

    pub fn endpoints(&self) -> Endpoints {
        let default = Endpoints::default();
        let pick = |given: &Option<String>, usual| given.clone().unwrap_or(usual);
        Endpoints {
            gamma: pick(&self.gamma_url, default.gamma),
            clob: pick(&self.clob_url, default.clob),
            live_data: pick(&self.live_data_url, default.live_data),
            binance: pick(&self.binance_url, default.binance),
        }
    }
}

/// Real money needs a person at a terminal who types the exact phrase. No option and no
/// environment variable skips it.
pub fn confirm(
    summary: &str,
    terminal: bool,
    mut answer: impl BufRead,
    mut out: impl Write,
) -> Result<()> {
    if !terminal {
        bail!("real mode asks to be confirmed at a terminal, and this is not one");
    }
    writeln!(out, "{summary}")?;
    write!(out, "Type exactly \"{PHRASE}\" to start: ")?;
    out.flush()?;
    let mut line = String::new();
    answer.read_line(&mut line)?;
    if line.trim_end_matches(['\r', '\n']) != PHRASE {
        bail!("not confirmed, nothing was sent");
    }
    Ok(())
}

/// What one bot brings to `launch`.
pub struct Bot<S: Strategy> {
    /// `maker` or `taker`.
    pub name: &'static str,
    pub strategy: S,
    pub asset: String,
    /// No order is sent on a book older than this.
    pub max_book_age_ms: i64,
    pub tick: Duration,
    /// Lines shown before the confirmation.
    pub notes: Vec<String>,
    /// Splits and merges with real money, for a bot that does. Unused on paper.
    pub pairs: Option<Box<dyn Splitting>>,
    /// Starts the feeds that run for the whole program.
    #[allow(clippy::type_complexity)]
    pub feeds: Box<dyn FnOnce(&Endpoints, Inputs<S::Extra>) + Send>,
    /// Starts the book feed of one market.
    #[allow(clippy::type_complexity)]
    pub books: Box<dyn Fn(&Endpoints, &Market, Inputs<S::Extra>) -> JoinHandle<()> + Send>,
}

fn summary<S: Strategy>(bot: &Bot<S>, limits: Limits) -> String {
    let about = bot.strategy.about();
    let mut text = format!(
        "\nREAL MONEY. updown-{} will send real orders.\n\n\
         Strategy: {} ({})\n  {}\n",
        bot.name, about.name, about.id, about.about
    );
    for (name, value) in &about.settings {
        text += &format!("  {name}: {value}\n");
    }
    text += &format!("Market: {} {MINUTES} minute Up or Down\n", bot.asset);
    text += "Limits in dollars:\n";
    for (name, value) in [
        ("largest order", limits.max_order),
        ("spent in one market", limits.max_market),
        ("spent in one day", limits.max_day),
        ("lost in one day, then it stops", limits.max_loss),
    ] {
        text += &format!("  {name}: {}\n", value.unwrap_or(0.0));
    }
    for note in &bot.notes {
        text += &format!("Note: {note}\n");
    }
    text
}

/// Runs a bot until it is asked to stop.
pub async fn launch<S: Strategy>(bot: Bot<S>, options: Options) -> Result<()> {
    options.check()?;
    updown_core::net::init_tls();
    if options.real {
        real_run(bot, options).await
    } else {
        println!("Paper mode: everything is simulated and no order is sent.");
        let gate = Gate::new(
            options.limits(),
            Ledger::default(),
            None,
            bot.max_book_age_ms,
        );
        let config = Config {
            paper: true,
            sync_every_ms: None,
        };
        run(
            bot,
            options,
            Arc::new(Paper::default()),
            gate,
            config,
            Vec::new(),
            None,
        )
        .await
    }
}

async fn real_run<S: Strategy>(mut bot: Bot<S>, options: Options) -> Result<()> {
    let keys = Keys::from_env()?;
    // Before anything else: a program that could not split must not start.
    let splitting = bot.pairs.take();
    if let Some(splitting) = &splitting {
        splitting.check(&keys)?;
    }
    let wallet = wallet_id(real::wallet_address(&keys)?.expose());
    let dir = state_dir()?;
    let _lock = lock(&dir, bot.name, &wallet)?;
    let file = dir.join(format!("{}-{wallet}.day.json", bot.name));
    let limits = options.limits();
    let mut ledger = Ledger::load(&file)?;
    ledger.roll(day_of(now_ms()), 0.0);
    if limits.max_loss.is_some_and(|max| ledger.loss() >= max) {
        bail!("the loss limit of the day is already reached: nothing more today");
    }

    real::check_location(real::CLOB_URL, None).await?;
    confirm(
        &summary(&bot, limits),
        std::io::stdin().is_terminal(),
        std::io::stdin().lock(),
        std::io::stdout(),
    )?;
    let pairs = splitting
        .map(|splitting| splitting.allow(&keys, limits))
        .transpose()?;

    let rests = bot.strategy.rests();
    let exchange = Arc::new(real::connect(real::CLOB_URL, &keys, rests).await?);

    // Orders left by an earlier run are cancelled, and the wallet is read, before the
    // first decision.
    let endpoints = options.endpoints();
    let start = window_start(now_ms() / 1000, MINUTES);
    let market = fetch_market(
        &http_client()?,
        &endpoints.gamma,
        &bot.asset,
        MINUTES,
        start,
    )
    .await
    .context("cannot find the market that is open")?;
    let found = recover(exchange.as_ref(), &market, rests).await?;
    let gate = Gate::new(limits, ledger, Some(file), bot.max_book_age_ms);
    if !gate.save() {
        bail!("cannot write the spending file");
    }

    let api = exchange.api_keys();
    let config = Config {
        paper: false,
        sync_every_ms: Some(SYNC_MS),
    };
    let account_feed = move |inputs: UnboundedSender<Input<S::Extra>>| {
        tokio::spawn(user::run(real::USER_URL.to_string(), api, move |news| {
            inputs.send(Input::News(news)).is_ok()
        }));
    };
    let feeds = bot.feeds;
    bot.feeds = Box::new(move |endpoints, inputs| {
        account_feed(inputs.clone());
        feeds(endpoints, inputs);
    });
    run(bot, options, exchange, gate, config, found, pairs).await
}

/// Cancels what an earlier run may have left in this market and reads what is held.
/// Returns `(token, shares)`.
pub async fn recover<X: Exchange>(
    exchange: &X,
    market: &Market,
    rests: bool,
) -> Result<Vec<(String, f64)>> {
    let mut found = Vec::new();
    for token in [&market.up_token, &market.down_token] {
        if rests {
            exchange
                .cancel_token(token.clone())
                .await
                .map_err(|e| anyhow::anyhow!("cannot cancel the orders left behind: {e}"))?;
        }
        let shares = exchange
            .holdings(token.clone())
            .await
            .map_err(|e| anyhow::anyhow!("cannot read what the wallet holds: {e}"))?;
        found.push((token.clone(), shares));
    }
    Ok(found)
}

async fn run<S: Strategy, X: Exchange>(
    bot: Bot<S>,
    options: Options,
    exchange: Arc<X>,
    gate: Gate,
    config: Config,
    found: Vec<(String, f64)>,
    pairs: Option<Arc<dyn Pairs>>,
) -> Result<()> {
    let endpoints = options.endpoints();
    let client = http_client()?;
    let files = Run::create(&options.runs_dir, bot.name, now_ms())
        .context("cannot create the folder of the run")?;
    println!("Writing to {}", files.dir().display());
    println!("Stop with Ctrl+C, or create a file named `stop` in that folder.");

    let (mut engine, replies) = Engine::new(bot.strategy, exchange, gate, config, now_ms());
    for (token, shares) in found {
        engine.found(token, shares);
    }
    if let Some(pairs) = pairs {
        engine.set_pairs(pairs);
    }
    let (inputs, received) = unbounded_channel();
    let (lookups, wanted) = unbounded_channel();
    (bot.feeds)(&endpoints, inputs.clone());
    tokio::spawn(look_up_results(
        client.clone(),
        endpoints.gamma.clone(),
        wanted,
        inputs.clone(),
    ));
    let (books, book_endpoints) = (bot.books, endpoints.clone());
    tokio::spawn(follow_markets(
        client,
        endpoints.gamma.clone(),
        bot.asset,
        MINUTES,
        inputs,
        move |market, inputs| books(&book_endpoints, market, inputs),
    ));

    let running = Running {
        bot: bot.name,
        engine,
        replies,
        inputs: received,
        lookups,
        files,
        tick: bot.tick,
    };
    let Outcome {
        reason,
        all_cancelled,
        ..
    } = running.run(stop_signal()).await;
    println!("Stopped ({reason}).");
    if !all_cancelled {
        bail!("an order may still be waiting: check your open orders on the exchange");
    }
    Ok(())
}

#[cfg(test)]
mod tests;

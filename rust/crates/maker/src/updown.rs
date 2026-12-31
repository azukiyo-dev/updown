//! Splits and merges with real money, through the `updown` command of the Python package:
//! this program signs neither. The permit and the keys go to that command only, in its
//! environment.

use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::time::Duration;

use anyhow::{anyhow, bail, Context, Result};
use serde::Deserialize;
use tokio::time::timeout;
use updown_exec::gate::Limits;
use updown_exec::keys::{self, Keys, Wallet};
use updown_exec::pairs::{Answer, Answered, Change, Pairs, Splitting};
use updown_exec::{clean, Secret};

pub const RELAYER_KEY: &str = "UPDOWN_RELAYER_KEY";
pub const RELAYER_ADDRESS: &str = "UPDOWN_RELAYER_ADDRESS";
const PERMIT: &str = "UPDOWN_PERMIT";
/// A split or a merge with no answer by then is given up.
const LIMIT: Duration = Duration::from_secs(120);

/// The command before the person allowed anything.
pub struct Updown {
    program: PathBuf,
    data: PathBuf,
    /// Key and address of the relayer, when both are set.
    relayer: Option<[Secret; 2]>,
}

impl Updown {
    pub fn new(program: PathBuf, data: PathBuf, env: impl Fn(&str) -> Option<String>) -> Updown {
        let get = |name| {
            let value = env(name).map(|v| v.trim().to_string());
            value.filter(|v| !v.is_empty()).map(Secret::new)
        };
        let relayer = get(RELAYER_KEY).zip(get(RELAYER_ADDRESS));
        Updown {
            program,
            data,
            relayer: relayer.map(|(key, address)| [key, address]),
        }
    }

    pub fn has_keys(&self) -> bool {
        self.relayer.is_some()
    }

    fn relayer(&self) -> Result<&[Secret; 2]> {
        self.relayer.as_ref().ok_or_else(|| {
            anyhow!(
                "set {RELAYER_KEY} and {RELAYER_ADDRESS}: splitting and merging need the \
                 relayer keys of Polymarket"
            )
        })
    }

    fn permit(&self, what: &[&str]) -> Command {
        let mut command = Command::new(&self.program);
        command.arg("permit").args(what);
        command.arg("--data").arg(&self.data);
        command
    }
}

impl Splitting for Updown {
    fn check(&self, keys: &Keys) -> Result<()> {
        if keys.wallet != Wallet::Deposit {
            bail!(
                "splitting needs an account opened with an email: {} must be deposit",
                keys::SIGNATURE_TYPE
            );
        }
        self.relayer()?;
        let program = self.program.display();
        let help = self
            .permit(&["--help"])
            .stdin(Stdio::null())
            .output()
            .with_context(|| {
                format!(
                    "cannot run {program}: install the Python package, or give the path of \
                     its command with --updown"
                )
            })?;
        if !help.status.success() {
            bail!("{program} has no permit command: it is too old, update the Python package");
        }
        Ok(())
    }

    fn allow(self: Box<Self>, keys: &Keys, limits: Limits) -> Result<Arc<dyn Pairs>> {
        let [relayer_key, relayer_address] = self.relayer()?.clone();
        // No more can be split than may be spent in a day.
        let most = limits.max_day.context("a permit needs --max-day")?;
        println!("\nNow allow the updown command to split and merge for this run.");
        let given = self
            .permit(&["--max", &most.to_string()])
            .stdin(Stdio::inherit())
            .stderr(Stdio::inherit())
            .stdout(Stdio::piped())
            .output()
            .context("cannot ask for the permit")?;
        // Its output is the token: it is never shown, also when something is wrong.
        let token = String::from_utf8_lossy(&given.stdout).trim().to_string();
        if !given.status.success() || token.is_empty() || token.contains(char::is_whitespace) {
            bail!("no permit was given: nothing was sent");
        }
        let mut secrets = vec![
            (PERMIT, Secret::new(token)),
            (keys::PRIVATE_KEY, keys.private_key.clone()),
            (RELAYER_KEY, relayer_key),
            (RELAYER_ADDRESS, relayer_address),
        ];
        secrets.extend(keys.funder.clone().map(|funder| (keys::FUNDER, funder)));
        Ok(Arc::new(Allowed {
            program: self.program,
            data: self.data,
            secrets,
            limit: LIMIT,
        }))
    }
}

/// The command once it has a permit.
struct Allowed {
    program: PathBuf,
    data: PathBuf,
    /// Variables of the command's environment.
    secrets: Vec<(&'static str, Secret)>,
    limit: Duration,
}

impl Pairs for Allowed {
    fn run(&self, change: Change, market: &str, pairs: f64) -> Answered {
        let action = match change {
            Change::Split => "split",
            Change::Merge => "merge",
        };
        let mut command = tokio::process::Command::new(&self.program);
        command
            .args([action, market])
            .arg(format!("{pairs:.2}"))
            .args(["--real", "--json", "--data"])
            .arg(&self.data)
            .env(keys::SIGNATURE_TYPE, "deposit")
            .envs(self.secrets.iter().map(|(name, s)| (*name, s.expose())))
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .kill_on_drop(true);
        let secrets: Vec<Secret> = self.secrets.iter().map(|s| s.1.clone()).collect();
        let limit = self.limit;
        Box::pin(async move {
            // A command that cannot be started has sent nothing.
            let Ok(child) = command.spawn() else {
                return Answer::Refused("cannot run the updown command".into());
            };
            let answer = match timeout(limit, child.wait_with_output()).await {
                Err(_) => Answer::Unknown("no answer in time".into()),
                Ok(Err(_)) => Answer::Unknown("its answer cannot be read".into()),
                Ok(Ok(output)) => read(action, pairs, &output.stdout),
            };
            hide(answer, &secrets)
        })
    }
}

/// The line of JSON that `updown split` and `updown merge` print with `--json`.
#[derive(Deserialize)]
struct Report {
    result: String,
    action: String,
    real: bool,
    pairs: Option<f64>,
    #[serde(default)]
    text: String,
}

/// Anything that does not say clearly what happened leaves a doubt.
fn read(action: &str, asked: f64, output: &[u8]) -> Answer {
    let unreadable = || Answer::Unknown("its answer cannot be read".into());
    let output = String::from_utf8_lossy(output);
    let line = output.lines().rev().find(|line| !line.trim().is_empty());
    let report = line.and_then(|line| serde_json::from_str::<Report>(line).ok());
    let Some(report) = report.filter(|r| r.action == action) else {
        return unreadable();
    };
    if !report.real {
        return Answer::Unknown("it answered that nothing real was sent".into());
    }
    match (report.result.as_str(), report.pairs) {
        ("done", Some(pairs)) if pairs > 0.0 => Answer::Done(pairs.min(asked)),
        ("refused", _) => Answer::Refused(report.text),
        ("unknown", _) => Answer::Unknown(report.text),
        _ => unreadable(),
    }
}

/// Takes the keys and the permit out of what the command said.
fn hide(answer: Answer, secrets: &[Secret]) -> Answer {
    let shown: Vec<&str> = secrets.iter().map(Secret::expose).collect();
    match answer {
        Answer::Refused(text) => Answer::Refused(clean(&text, &shown)),
        Answer::Unknown(text) => Answer::Unknown(clean(&text, &shown)),
        done => done,
    }
}

#[cfg(test)]
mod tests;

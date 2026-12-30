//! One real bot of a kind per wallet, and the folder where its spending is kept.

use std::fs::{self, File, OpenOptions};
use std::path::{Path, PathBuf};

use anyhow::{anyhow, Context, Result};

/// Held while the program runs. The system releases it when the program ends, however it
/// ends.
#[derive(Debug)]
pub struct Lock(#[allow(dead_code)] File);

/// `.updown` in the home folder. It is the same wherever the program is started from, so
/// that the spending of the day cannot be left behind.
pub fn state_dir() -> Result<PathBuf> {
    let home = std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .filter(|h| !h.is_empty())
        .ok_or_else(|| anyhow!("no home folder is set"))?;
    Ok(PathBuf::from(home).join(".updown"))
}

/// A short name for a wallet that does not show its address. It must not change between
/// versions of the program, so it is computed here (FNV-1a).
pub fn wallet_id(address: &str) -> String {
    let hash = address
        .to_ascii_lowercase()
        .bytes()
        .fold(0xcbf2_9ce4_8422_2325_u64, |hash, byte| {
            (hash ^ u64::from(byte)).wrapping_mul(0x0100_0000_01b3)
        });
    format!("{hash:016x}")
}

pub fn lock(dir: &Path, bot: &str, wallet: &str) -> Result<Lock> {
    fs::create_dir_all(dir).context("cannot create the .updown folder")?;
    let file = OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(dir.join(format!("{bot}-{wallet}.lock")))
        .context("cannot open the lock file")?;
    file.try_lock()
        .map_err(|_| anyhow!("another real {bot} already runs for this wallet"))?;
    Ok(Lock(file))
}

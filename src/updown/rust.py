"""Find and start the bots written in Rust. They are optional."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from updown import rules

SIMULATOR = "updown-maker-sim"
# groups of strategies of the simulator, and how many they hold
FAMILIES = {
    "core": 25,
    "reference": 4,
    "timing": 17,
    "depth": 11,
    "limits": 22,
    "exits": 4,
    "fair-price": 21,
    "favorites": 36,
    "sales": 7,
    "zones": 10,
    "learned": 8,
    "ladders": 28,
    "binance": 55,
    "pair-seller": 111,
}
BUILD = "cargo build --release --manifest-path rust/Cargo.toml"


def find(name: str = SIMULATOR) -> Path | None:
    """The program, built in this folder, in the source folder, or installed."""
    file = name + (".exe" if os.name == "nt" else "")
    source = Path(__file__).resolve().parents[2]
    for folder in (Path.cwd(), source):
        path = folder / "rust" / "target" / "release" / file
        if path.exists():
            return path
    installed = shutil.which(name)
    return Path(installed) if installed else None


def start_simulator(folder: Path, asset: str, minutes: int, family: str = "") -> int:
    """Start the market making simulator and return its process id. Without a family, it
    tries its standard strategies. `all` is every one."""
    program = find()
    if program is None:
        raise ValueError(f"The Rust part is not built. Run: {BUILD}")
    if asset not in rules.ASSETS or minutes not in rules.MINUTES:
        raise ValueError(f"No market for {asset} {minutes} minutes")
    if family and family != "all" and family not in FAMILIES:
        raise ValueError(f"The simulator has no family named {family}")
    command = [str(program), "--asset", asset, "--minutes", str(minutes)]
    command += ["--runs-dir", str(folder.resolve())]
    if family:
        command += ["--strategies", family]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    return process.pid

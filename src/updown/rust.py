"""Find and start the bots written in Rust. They are optional."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from updown import rules

SIMULATOR = "updown-maker-sim"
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


def start_simulator(folder: Path, asset: str, minutes: int) -> int:
    """Start the market making simulator and return its process id."""
    program = find()
    if program is None:
        raise ValueError(f"The Rust part is not built. Run: {BUILD}")
    if asset not in rules.ASSETS or minutes not in rules.MINUTES:
        raise ValueError(f"No market for {asset} {minutes} minutes")
    command = [str(program), "--asset", asset, "--minutes", str(minutes)]
    command += ["--runs-dir", str(folder.resolve())]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    return process.pid

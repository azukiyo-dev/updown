"""Keep the analyzed wallets in one folder.

index.json              one short entry per wallet
<address>.json          last result
<address>.raw.json.gz   downloaded rows, completed at each analysis
markets.json.gz         what is known about the markets, shared by all wallets
"""

from __future__ import annotations

import gzip
import json
import os
import re
import time
import zlib
from pathlib import Path

ADDRESS = re.compile(r"0x[0-9a-f]{40}")
INDEX = "index.json"
MARKETS = "markets.json.gz"


def check_address(address: str) -> str:
    """The address in lower case. It names files, so nothing else gets through."""
    text = str(address or "").strip().lower()
    if not ADDRESS.fullmatch(text):
        raise ValueError(f"not a wallet address (0x and 40 characters): {text[:60]!r}")
    return text


class Store:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def add(self, address: str, result: dict, raw: dict) -> None:
        address = check_address(address)
        self._write(f"{address}.raw.json.gz", raw)
        self._write(f"{address}.json", result)
        index = self._load(INDEX) or {}
        index[address] = _entry(address, result)
        self._write(INDEX, index)

    def list(self) -> list[dict]:
        """One entry per wallet, the latest analysis first."""
        entries = (self._load(INDEX) or {}).values()
        return sorted(entries, key=lambda entry: entry["analyzed"], reverse=True)

    def read(self, address: str) -> dict | None:
        return self._load(f"{check_address(address)}.json")

    def read_raw(self, address: str) -> dict | None:
        return self._load(f"{check_address(address)}.raw.json.gz")

    def delete(self, address: str) -> bool:
        """Forget a wallet. False when there was nothing about it."""
        address = check_address(address)
        found = False
        for name in (f"{address}.json", f"{address}.raw.json.gz"):
            path = self.folder / name
            found = found or path.exists()
            path.unlink(missing_ok=True)
        index = self._load(INDEX) or {}
        if index.pop(address, None):
            self._write(INDEX, index)
            found = True
        return found

    def read_markets(self) -> dict:
        return self._load(MARKETS) or {}

    def add_markets(self, infos: dict) -> None:
        if infos:
            self._write(MARKETS, {**self.read_markets(), **infos})

    def _load(self, name: str):
        """A missing or damaged file gives None: the next analysis writes it again."""
        path = self.folder / name
        try:
            data = path.read_bytes()
            if name.endswith(".gz"):
                data = gzip.decompress(data)
            return json.loads(data)
        except (FileNotFoundError, EOFError, ValueError, gzip.BadGzipFile, zlib.error):
            return None

    def _write(self, name: str, value) -> None:
        """Write in one step, so a crash never leaves half a file."""
        self.folder.mkdir(parents=True, exist_ok=True)
        data = json.dumps(value, separators=(",", ":")).encode()
        if name.endswith(".gz"):
            data = gzip.compress(data, compresslevel=6)
        temporary = self.folder / f"{name}.tmp"
        temporary.write_bytes(data)
        for _ in range(20):
            try:
                return os.replace(temporary, self.folder / name)
            except PermissionError:
                time.sleep(0.05)  # Windows refuses while another program reads the file
        os.replace(temporary, self.folder / name)


def _entry(address: str, result: dict) -> dict:
    summary, coverage = result["summary"], result["coverage"]
    profile = result["profile"]
    return {
        "address": address,
        "name": profile.get("name") or profile.get("pseudonym"),
        "analyzed": result["generated"],
        "first": coverage["first"],
        "last": coverage["last"],
        "trades": summary["trades"],
        "markets": summary["markets"],
        "volume": summary["volume"],
        "pnl_total": summary["pnl_total"],
        "pnl_net": summary["pnl_net"],
        "winrate": summary["winrate"],
        "maker_pct": summary["maker_pct"],
        "families": [row["key"] for row in result["tables"]["family"][:3]],
    }

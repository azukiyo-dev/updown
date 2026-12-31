"""The results of a search and of a check, in a file and in words."""

from __future__ import annotations

import csv
import time
from pathlib import Path

from updown.search.find import Row, Search, holds, kept

COLUMNS = (
    "status", "search_profit", "search_played", "search_won", "check_profit", "check_played",
    "check_won", "kept", "best3_of_check", "worst_fall", "fees", "holds",
)  # fmt: skip
CHECKED = ("verdict", "score", "passes", "strong", "weak")


def new_file(search: Search, folder: Path | str) -> Path:
    """A name that is still free, in the folder of the searches."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    plan = search.plan
    name = f"{search.start.id}-{plan.asset}-{plan.minutes}-{time.strftime('%Y%m%d-%H%M%S')}"
    path, again = folder / f"{name}.csv", 2
    while path.exists():
        path, again = folder / f"{name}-{again}.csv", again + 1
    return path


def save(search: Search, path: Path) -> Path:
    """One line per combination, the best first, then the ones dropped early."""
    ranked = search.ranked()
    checked = CHECKED if any(row.checks for row in ranked) else ()
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["rank", "strategy", *search.keys, *COLUMNS, *checked])
        for rank, row in enumerate(ranked, 1):
            writer.writerow(_line(search, row, rank) + [row.checks.get(c, "") for c in checked])
        for row in sorted(search.out, key=lambda r: r.number):
            writer.writerow(_line(search, row, "") + [""] * len(checked))
    return path


def _line(search: Search, row: Row, rank: int | str) -> list:
    s, c = row.search, row.check
    values = [f"{row.values[key]:.10g}" for key in search.keys]
    first = [rank, search.text(row), *values]
    searched = [round(s.profit, 2), s.played, s.won]
    if row.dropped:
        status = f"dropped after {row.dropped} markets"
        return [*first, status, *searched, "", "", "", "", "", "", "", ""]
    return [
        *first,
        "kept",
        *searched,
        round(c.profit, 2) if c.markets else "",
        c.played if c.markets else "",
        c.won if c.markets else "",
        round(kept(row, search.cash), 3) if c.markets else "",
        round(sum(c.best) / c.profit, 3) if c.profit > 0 else "",
        round(s.fall, 2),
        round(s.fees + c.fees, 2),
        holds(row, search.cash),
    ]


def duration(seconds: float) -> str:
    seconds = max(1, round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min {seconds % 60:02d} s"
    return f"{seconds // 3600} h {seconds % 3600 // 60:02d} min"


def progress(search: Search) -> str:
    done, total = search.done, search.total
    filled = 20 * done // total
    line = f"[{'#' * filled}{'.' * (20 - filled)}] {done / total:4.0%}  {done:,} of {total:,} tried"
    if search.dropped:
        line += f", {search.dropped:,} dropped early"
    left = search.left()
    if left and done < total and not search.stopped:
        line += f", about {duration(left)} left"
    return line


def changes(search: Search, row: Row) -> str:
    """What a row changes from the current settings."""
    now = search.start.values
    words = [f"{key}={value:.10g}" for key, value in row.values.items() if value != now[key]]
    return " ".join(words) or "(the current settings)"


def table(search: Search, count: int) -> list[str]:
    """The best results, those with the same numbers shown once."""
    best = search.best(count)
    checked = search.markets_checked
    share = round(100 * search.markets_searched / (search.markets_searched + checked))
    if checked:
        lines = [
            f"Best on the search part. The last {100 - share}% never changes the order.",
            f"    #  {f'first {share}%':>11} {f'last {100 - share}%':>11}  {'played':>9}"
            f"  {'holds':32} settings",
        ]
    else:
        lines = [
            "Too few markets to keep some apart: these results were not checked.",
            f"    #  {'profit':>11}  {'played':>9}  settings",
        ]
    for rank, (row, others) in enumerate(best, 1):
        s, c = row.search, row.check
        words = changes(search, row) + (f"  (+{others} with the same results)" if others else "")
        if checked:
            played = f"{s.played}+{c.played}"
            lines.append(
                f"  {rank:3}  {s.profit:+11.2f} {c.profit:+11.2f}  {played:>9}"
                f"  {holds(row, search.cash):32} {words}"
            )
        else:
            lines.append(f"  {rank:3}  {s.profit:+11.2f}  {s.played:>9}  {words}")
    return lines


def checked_table(search: Search, rows: list[Row]) -> list[str]:
    """What `updown check` says about the best ones."""
    ranks = {row.number: rank for rank, (row, _) in enumerate(search.best(search.total), 1)}
    lines = [f"    #  {'verdict':10} passes every test"]
    for row in rows:
        rank = ranks.get(row.number, "")
        lines.append(f"  {rank:>3}  {WORDS[row.checks['verdict']]:10} {row.checks['passes']}")
    return lines


WORDS = {
    "holds": "holds up", "fragile": "fragile", "luck": "luck", "loses": "loses",
    "few": "too few", "none": "no play",
}  # fmt: skip


def check_text(told: dict) -> list[str]:
    """A check, in words."""
    marks = {True: "pass", False: "FAIL", None: " -- "}
    lines = [f"  {marks[t['passed']]}  {t['name']:16} {t['text']}" for t in told["tests"]]
    lines.append("")
    if told["slices"]:
        lines += _listed("Slices", [f"{value:+.2f}" for value in told["slices"]])
    if told["days"]:
        lines += _listed("Days", [f"{d['day']} {d['profit']:+.2f}" for d in told["days"]])
    lines += _listed("Hours (UTC)", [f"{h['hours']} {h['profit']:+.2f}" for h in told["hours"]])
    if told["coins"]:
        coins = [
            f"{c['asset']} {c['profit']:+.2f} ({c['played']} played"
            f"{'' if c['counts'] else ', does not count'})"
            for c in told["coins"]
        ]
        lines += _listed("Other coins", coins)
    lines += ["", f"Verdict: {told['title']}. {told['advice']}"]
    if told["strong"]:
        lines.append(f"Strong: {'; '.join(told['strong'])}.")
    if told["weak"]:
        lines.append(f"Weak: {'; '.join(told['weak'])}.")
    return lines


def _listed(name: str, items: list[str], width: int = 100) -> list[str]:
    """Several values, on as many lines as needed."""
    lines = [f"{name}:"]
    for item in items:
        if len(lines[-1]) + len(item) + 3 > width:
            lines.append(" " * (len(name) + 1))
        lines[-1] += f" {item},"
    lines[-1] = lines[-1].removesuffix(",")
    return lines

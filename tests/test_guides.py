"""The guides must follow the code."""

import re
from pathlib import Path

import pytest

from updown.cli import build_parser
from updown.strategies import BUILT_IN, make

ROOT = Path(__file__).parents[1]
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]


def test_every_strategy_is_in_the_guide():
    text = (ROOT / "docs" / "strategies.md").read_text(encoding="utf-8")
    told = set(re.findall(r"^\| `([a-z-]+)` \|", text, re.M))
    assert told == {cls.id for cls in BUILT_IN}
    assert f"comes with {len(BUILT_IN)} strategies" in text


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_the_commands_of_the_guides_exist(page):
    text = page.read_text(encoding="utf-8")
    blocks = "\n".join(re.findall(r"```\n(.+?)```", text, re.S))
    for line in re.findall(r"^updown (.+)$", blocks, re.M):
        words = [a or b for a, b in re.findall(r'"([^"]+)"|(\S+)', line)]
        args = build_parser().parse_args(words)
        for strategy in getattr(args, "strategy", None) or []:
            if words[0] == "backtest" and strategy != "two-minutes-left":
                if not strategy.startswith("two-minutes-left"):
                    make(strategy)


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_the_links_of_the_guides_lead_somewhere(page):
    text = page.read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
        if not link.startswith("http"):
            assert (page.parent / link).exists(), link

import re
from pathlib import Path

import pytest
from helpers import tape

from updown.backtest import run
from updown.strategies import load, make

ROOT = Path(__file__).parents[1]
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), ROOT / "rust" / "README.md"]


def test_the_strategy_of_the_guide_works(tmp_path):
    text = (ROOT / "docs" / "write-a-strategy.md").read_text(encoding="utf-8")
    code = re.search(r"```python\n(from updown.*?)```", text, re.S).group(1)
    (tmp_path / "mine.py").write_text(code, encoding="utf-8")
    known = load(tmp_path)
    (result,) = run([tape(bid=0.80)], [make("two-minutes-left", known)])
    assert result.summary()["played"] == 1


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.name)
def test_the_links_lead_somewhere(page):
    text = page.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)#\s]+)", text) + re.findall(r'(?:src|srcset)="([^"]+)"', text)
    for link in links:
        if not link.startswith("http"):
            assert (page.parent / link).exists(), link

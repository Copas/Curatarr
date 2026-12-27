"""The guides and the app point to pages by the names the menu gives them."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUIDES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
TEMPLATES = sorted((ROOT / "curatarr" / "templates").glob("*.html"))
# Names the menu had before 0.3.0, as directions to a page.
OLD = re.compile(
    r"\bEnhance →|\bReview →|\bPosters →|\bOverview →|\b(?:on|from) (?:Problems|Overview)\b"
    r"|Library → (?:Browse|Free up|Posters|Shows by)"
    r"|Settings → (?:Integrations|Acquisition|Retention|Household choices|Operations|Curation)\b"
)


@pytest.mark.parametrize("page", [*GUIDES, *TEMPLATES], ids=lambda p: p.name)
def test_no_page_is_called_by_its_old_name(page):
    text = re.sub(r"\{#.*?#\}", "", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    assert OLD.findall(text) == []

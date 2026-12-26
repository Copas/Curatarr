"""Settings' front page: every setting listed, found, and linked to its place."""

import re

import pytest

from curatarr import autofix, settings_index
from curatarr.routes import POLICY_FIELDS

PAGES = {
    "main.settings": "/settings",
    "household": "/rules/household",
    "main.chapter_settings": "/chapters/settings",
}


@pytest.mark.parametrize("key", PAGES)
def test_every_card_is_listed(client, key):
    page = client.get(PAGES[key]).text
    cards = set(re.findall(r'class="setting-card" id="([^"]+)"', page))
    listed = {card for card, _, _ in settings_index.CARDS[key]}
    assert cards and cards <= listed  # a new card has to be added to the list
    assert all(f'id="{card}"' in page for card in listed)  # and no link is dead


def test_every_rule_and_fix_is_listed_and_its_link_lands_on_it(client):
    page = client.get("/settings/all").text
    rules = client.get("/rules/acquisition").text + client.get("/rules/retention").text
    for key in POLICY_FIELDS:
        assert f'#rule-{key}"' in page and f'id="rule-{key}"' in rules
    fixes = client.get("/rules/automatic").text
    assert set(autofix.SHORT) == set(autofix.KINDS)
    for kind in autofix.KINDS:
        assert f'#fix-{kind}"' in page and f'id="fix-{kind}"' in fixes


def test_finds_a_setting_by_what_its_about(client):
    page = client.get("/settings/all?q=roku").text
    assert "Seeking on Roku" in page and "Sync schedule" not in page
    page = client.get("/settings/all?q=halloween").text
    assert "Seasonal shelves" in page and "1 found" in page
    assert 'id="settings-none" hidden' not in client.get("/settings/all?q=zzz").text


def test_says_how_things_stand(client):
    page = client.get("/settings/all").text
    assert "Dry run: nothing is deleted" in page
    assert "Not connected: " in page
    assert f"of {len(autofix.KINDS)} on" in page

import re

from curatarr import db
from curatarr.demo import seed_demo
from curatarr.models import LifecycleAction, MediaIdentity


def _active(page):
    return re.findall(
        r'class="app-nav-link active" href="[^"]*" aria-current="page">'
        r"<svg.*?</svg><span>([^<]+)<",
        page,
        re.DOTALL,
    )


def test_navigation_marks_the_current_section(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    client.post("/demo/simulate", data={"choice": "complete_episode"})
    media = db.session.query(MediaIdentity).first()
    action = db.session.query(LifecycleAction).first()
    library = media.library
    expected = {
        "/": "Home",
        "/rules/acquisition": "Settings",
        f"/rules/acquisition?scope={library.id}": "Settings",
        "/rules/retention": "Settings",
        f"/libraries/{library.id}/policy": "Settings",
        "/review": "To do",
        "/titles": "Library",
        f"/titles/{media.id}": "Library",
        "/history": "History",
        f"/history/{action.id}": "History",
        "/settings": "Settings",
        "/setup": "Settings",
        "/operations": "Settings",
        "/chapters/settings": "Settings",
        "/chapters": "Care",
        "/chapters/files": "Care",
        "/chapters/markers": "Care",
        "/chapters/dubs": "To do",
        "/chapters/problems": "To do",
        "/library/posters": "Pictures",
        "/library/posters/gallery": "Pictures",
        "/library/posters/looks": "Pictures",
        "/search?q=demo": "Library",
    }
    for url, label in expected.items():
        assert _active(client.get(url).text) == [label], url


def test_library_browse_filters_and_paginates(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    first = client.get("/titles").text
    assert "Browse titles" in first
    assert "70 titles" in first
    assert "Next" in first
    assert "Demo Movie 01" in first
    second = client.get("/titles?page=2").text
    assert "Previous" in second
    for page in ("3", "9" * 24):
        last = client.get(f"/titles?page={page}")
        assert last.status_code == 200
        assert "70 titles" in last.text
        assert "Previous" in last.text
        assert "No titles discovered yet" not in last.text
    movies = client.get("/titles?type=movie&q=Demo+Movie+07").text
    assert "Demo Movie 07" in movies and "1 title" in movies
    assert client.get("/titles?type=unknown").status_code == 400


def test_phone_tab_bar_and_more_page(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    page = client.get("/review").text
    tabs = re.findall(r'class="app-tab( active)?" href="([^"]+)"', page)
    assert [href for _active, href in tabs] == [
        "/",
        "/review",
        "/titles",
        "/library/posters",
        "/more",
    ]
    assert [href for active, href in tabs if active] == ["/review"]
    more = client.get("/more").text
    for href in (
        "/chapters",
        "/history",
        "/settings",
        "/chapters/settings",
        "/operations",
        "/rules/household",
        "/rules/automatic",
    ):
        assert f'href="{href}"' in more
    # Care, History and Settings live under More on a phone.
    assert 'class="app-tab active" href="/more"' in client.get("/history").text


def test_search_finds_titles_and_says_when_nothing_matches(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    page = client.get("/search?q=Demo+Movie+07").text
    assert "Demo Movie 07" in page and ">Titles<" in page
    # What was said follows, fetched by the page: titles don't wait for it.
    assert 'data-said="/search/said?q=Demo+Movie+07&amp;titles=1"' in page
    assert "search-said.js" in page and "Searching what was said" in page
    assert "No matches" not in client.get("/search/said?q=Demo+Movie+07&titles=1").text
    assert "No matches" in client.get("/search/said?q=zzzz-nothing&titles=0").text


def test_overview_lists_what_needs_someone(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    client.post("/reconcile")
    from curatarr.models import PurgeCandidate

    leaving = db.session.query(PurgeCandidate).filter_by(state="LEAVING_SOON").first()
    waiting = db.session.query(PurgeCandidate).filter_by(state="REVIEW").count()
    assert leaving and waiting  # the demo library has both
    page = client.get("/").text
    needs = page.split('id="needs-heading"')[1].split("</section>")[0]
    # Leaving Soon is decided: a card of its own, not something that needs you
    # (under the list it read as part of the row above).
    assert f"/review/{leaving.id}/keep" not in needs and "Leaving soon" not in needs
    card = page.split('id="leaving-heading"')[1].split("</section>")[0]
    assert "unless someone watches" in card
    assert f"{waiting} titles waiting for a decision" in needs
    response = client.post(f"/review/{leaving.id}/keep", data={"back": "overview"})
    assert response.headers["Location"] == "/"


def test_the_to_do_number_counts_what_waits_for_a_person(app, client, monkeypatch):
    """The menu, its tabs and Home's heading agree; failed jobs count as one."""
    from curatarr import todo

    app.config["DEMO_MODE"] = True
    seed_demo()
    found = {"review": 2, "problems": 3, "dubs": 1, "identity": 0, "pictures": 4}
    monkeypatch.setattr(todo, "count_all", lambda: {**found, "failed": 40})
    page = client.get("/").text
    assert '<span class="nav-badge">11</span>' in page
    assert '<span class="tab-badge">11</span>' in page
    assert "11 things need you." in page
    tabs = client.get("/review").text.split('aria-label="To do pages"')[1]
    tabs = tabs.split("</nav>")[0]
    assert re.findall(r'nav-badge">(\d+)<', tabs) == ["2", "3", "1", "4", "40"]
    assert "Wrong episodes" not in tabs


def test_the_to_do_number_is_kept_until_something_changes(app, client, monkeypatch):
    from curatarr import todo

    counted = []
    monkeypatch.setattr(
        todo, "count_all", lambda: counted.append(1) or {"review": len(counted)}
    )
    app.testing = False
    with app.app_context():
        assert todo.counts() == todo.counts() == {"review": 1}
        client.post("/preferences/theme", data={"theme": "dark"})
        assert todo.counts() == {"review": 2}


def test_history_quick_filters(app, client):
    from curatarr.services import audit

    audit("would_delete", None, "Nobody watched it", "a")
    audit(
        "sonarr_season_search", None, "Alex finished S01E01", "b", state="FAILED_FINAL"
    )
    db.session.commit()

    def listed(show):
        page = client.get(f"/history?show={show}").text
        return ["Nobody watched it" in page, "Alex finished S01E01" in page]

    assert listed("") == [True, True]
    assert listed("cleanup") == [True, False]
    assert listed("downloads") == listed("failed") == [False, True]
    assert ">Failed</td>" in client.get("/history?show=failed").text

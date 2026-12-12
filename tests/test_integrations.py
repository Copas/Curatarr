import pytest
import requests

from curatarr.integrations import (
    IntegrationError,
    RadarrClient,
    SonarrClient,
    normalized_url,
)


class FakeResponse:
    content = b"{}"

    def __init__(self):
        self.headers = {"Content-Type": "application/json"}

    def raise_for_status(self):
        return None

    def json(self):
        return {}


class FakeSession:
    def __init__(self):
        self.calls = []

    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return FakeResponse()


def test_radarr_deletion_has_no_import_exclusion():
    session = FakeSession()
    RadarrClient("http://radarr.example.local:7878/", "dummy", session).delete_movie(42)
    args, kwargs = session.calls[0]
    assert args == ("DELETE", "http://radarr.example.local:7878/api/v3/movie/42")
    assert kwargs["params"] == {"deleteFiles": "true", "addImportExclusion": "false"}
    assert kwargs["timeout"] == (5, 60)


def test_client_errors_are_sanitized():
    class FailingSession:
        calls = 0

        def request(self, *_args, **_kwargs):
            self.calls += 1
            raise requests.Timeout("secret-token-in-url")

    session = FailingSession()
    client = RadarrClient("http://radarr.example.local", "dummy", session)
    with pytest.raises(IntegrationError) as exc:
        client.health()
    assert "secret-token" not in str(exc.value)
    assert session.calls == 3
    with pytest.raises(IntegrationError):
        client.delete_movie(42)
    assert session.calls == 4
    with pytest.raises(ValueError):
        normalized_url("http://user:pass@radarr.example.local")


def test_jellyfin_api_key_uses_mediabrowser_authorization():
    from curatarr.integrations import JellyfinClient

    session = FakeSession()
    JellyfinClient("http://jellyfin.example.local:8096", "dummy", session).users()
    headers = session.calls[0][1]["headers"]
    assert 'Token="dummy"' in headers["Authorization"]
    assert headers["Authorization"].startswith("MediaBrowser ")
    assert "X-Emby-Token" not in headers
    session = FakeSession()
    JellyfinClient("http://jellyfin.example.local:8096", "", session).request(
        "GET", "/System/Info/Public"
    )
    assert "Authorization" not in session.calls[0][1]["headers"]


def test_jellyfin_listings_never_collapse_collections():
    """Live: collapsing hid 849 of 979 movies that sat in SmartLists box sets."""
    from curatarr.integrations import JellyfinClient

    session = FakeSession()
    client = JellyfinClient("http://jellyfin.example.local:8096", "dummy", session)
    client.items("library", 0, 100)
    client.user_items("user", "library", 0, 100)
    for _args, kwargs in session.calls:
        assert kwargs["params"]["CollapseBoxSetItems"] == "false"


def test_monitor_season_sets_only_that_season_and_reports_changes():
    series = {
        "id": 7,
        "seasons": [
            {"seasonNumber": 1, "monitored": False},
            {"seasonNumber": 2, "monitored": False},
        ],
    }
    calls = []

    class SeriesSonarr(SonarrClient):
        def request(self, method, path, **kwargs):
            calls.append((method, path, kwargs.get("json")))
            return series

    sonarr = SeriesSonarr("http://sonarr.example.local:8989/", "dummy")
    assert sonarr.monitor_season(7, 2) is True
    method, path, body = calls[-1]
    assert (method, path) == ("PUT", "/api/v3/series/7")
    assert [s["monitored"] for s in body["seasons"]] == [False, True]
    calls.clear()
    assert sonarr.monitor_season(7, 2) is False  # already monitored: no PUT
    assert [c[0] for c in calls] == ["GET"]
    assert sonarr.monitor_season(7, 9) is False  # unknown season


def test_jellyfin_item_uses_the_item_list_not_the_single_item_route():
    """Jellyfin 12.2 rejects GET /Items/{id} with an API key and no user."""
    from curatarr.integrations import JellyfinClient

    calls = []

    class ListJellyfin(JellyfinClient):
        def request(self, method, path, **kwargs):
            calls.append((method, path, kwargs.get("params")))
            return {"Items": [{"Id": "abc", "ProviderIds": {"Tvdb": "1"}}]}

    item = ListJellyfin("http://jellyfin.example.local:8096", "dummy").item("abc")
    assert item["ProviderIds"] == {"Tvdb": "1"}
    assert calls == [("GET", "/Items", {"Ids": "abc", "Fields": "ProviderIds"})]


def test_jellyfin_item_missing_is_an_integration_error():
    from curatarr.integrations import JellyfinClient

    class EmptyJellyfin(JellyfinClient):
        def request(self, method, path, **kwargs):
            return {"Items": []}

    with pytest.raises(IntegrationError):
        EmptyJellyfin("http://jellyfin.example.local:8096", "dummy").item("gone")


def test_a_playlist_is_replaced_entry_by_entry():
    """Jellyfin 12.4 answers 400 to POST /Playlists/{id} (and to reading the
    playlist) from an API key, so the Picks playlists stopped updating; its
    item calls work: the old entries are removed, the new films added."""
    from curatarr.integrations import JellyfinClient

    class Session(FakeSession):
        def request(self, *args, **kwargs):
            self.calls.append((args, kwargs))
            response = FakeResponse()
            if args[0] == "GET":
                body = {
                    "Items": [
                        {"Id": "a", "PlaylistItemId": "e1"},
                        {"Id": "b", "PlaylistItemId": "e2"},
                    ]
                }
                response.json = lambda: body
            return response

    session = Session()
    JellyfinClient("http://jellyfin.example.local:8096", "dummy", session).set_playlist(
        "pl", ["c", "d"], "u1"
    )
    sent = [
        (args[0], args[1].split("8096")[1], kwargs.get("params"))
        for args, kwargs in session.calls
    ]
    assert sent[1:] == [
        ("DELETE", "/Playlists/pl/Items", {"entryIds": "e1,e2"}),
        ("POST", "/Playlists/pl/Items", {"ids": "c,d", "userId": "u1"}),
    ]
    assert not any(path == "/Playlists/pl" for _m, path, _p in sent)


def test_every_film_is_asked_for_with_collections_unfolded():
    """Asked for every film and show, Jellyfin folds the films in a
    collection into the collection unless told not to: the poster check saw
    851 of 1,981 titles, and Picks never suggested a film in one."""
    from curatarr.integrations import JellyfinClient

    session = FakeSession()
    jellyfin = JellyfinClient("http://jellyfin.example.local:8096", "dummy", session)
    jellyfin.titles_with_posters()
    jellyfin.unplayed_movies("u1")
    for _args, kwargs in session.calls:
        assert kwargs["params"]["CollapseBoxSetItems"] == "false"


def test_a_replaced_release_is_ignored_on_every_indexer(monkeypatch):
    import re

    from curatarr.integrations import release_pattern

    pattern = release_pattern("Film.2026.1080p.WEBRip.AAC5.1-GROUP")
    found = re.compile(pattern[1:-2], re.IGNORECASE)
    # The same upload, however an indexer spells it.
    assert found.search("Film.2026.1080p.WEBRip.AAC5.1-GROUP")
    assert found.search("Film 2026 1080p WEBRip AAC5 1-GROUP")
    assert found.search("film_2026_1080p_webrip_aac5_1_group-Obfuscated")
    # Another release isn't.
    assert not found.search("Film.2026.1080p.WEBRip.HC.AAC5.1-GROUP")
    assert not found.search("Film.2026.1080p.WEBRip.AAC5.1-GROUPX")

    radarr = RadarrClient("http://radarr.example.local", "dummy")
    sent = []

    def request(method, path, json=None, **_):
        sent.append((method, path, json))
        if (method, path) == ("GET", "/api/v3/tag"):
            return []
        if (method, path) == ("POST", "/api/v3/tag"):
            return {"id": 9, "label": json["label"]}
        if (method, path) == ("GET", "/api/v3/releaseprofile"):
            return []
        if method == "GET":
            return {"id": 7, "tags": []}
        return json

    monkeypatch.setattr(radarr, "request", request)
    radarr.ignore_replaced(7, "Film.2026.1080p.WEBRip.AAC5.1-GROUP", "Film")
    tag = next(j for m, p, j in sent if (m, p) == ("POST", "/api/v3/tag"))
    assert tag["label"] == "curatarr-replaced-7"
    profile = next(
        j for m, p, j in sent if (m, p) == ("POST", "/api/v3/releaseprofile")
    )
    assert profile["ignored"] == [pattern] and profile["tags"] == [9]
    movie = next(j for m, p, j in sent if (m, p) == ("PUT", "/api/v3/movie/7"))
    assert movie["tags"] == [9]

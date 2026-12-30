"""The one install of everything: keys, the first page and introducing the
apps to each other (together.py, everything/compose.yaml)."""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from flask import g

from curatarr import db, together
from curatarr.integrations import IntegrationError
from curatarr.models import Integration
from curatarr.secrets import decrypt_secret
from curatarr.services import set_setting, setting


@pytest.fixture
def everything(app, monkeypatch):
    app.config.update(TOGETHER=True, ALLOW_UNAUTHENTICATED=False)
    monkeypatch.setattr(together, "asleep", list)
    monkeypatch.setattr(together, "is_new", lambda: True)
    return app.test_client()


def _prepare(tmp_path):
    together.prepare(tmp_path / "configs", tmp_path / "data", os.getuid(), os.getgid())
    return tmp_path / "configs", tmp_path / "data"


def test_every_app_gets_its_own_key_once(tmp_path):
    (tmp_path / "data").mkdir()
    configs, data = _prepare(tmp_path)
    keys = json.loads((configs / "curatarr/together.json").read_text())
    assert len(set(keys.values())) == 4
    assert keys["sonarr"] in (configs / "sonarr/config.xml").read_text()
    ini = (configs / "sabnzbd/sabnzbd.ini").read_text()
    assert keys["sabnzbd"] in ini and "complete_dir = /data/usenet/complete" in ini
    # Only Curatarr's own folder has the key that opens the rest.
    assert keys["secret"] not in (configs / "sonarr/config.xml").read_text() + ini
    mode = (configs / "curatarr/together.json").stat().st_mode
    assert stat.S_IMODE(mode) == 0o600
    # Jellyfin passes over an empty library, and what arrives in it later.
    assert any((data / "media/tv").iterdir())
    assert (data / "media/movies").is_dir() and (data / "usenet/complete").is_dir()

    # The apps change their files; a restart keeps them, and the keys.
    (configs / "sonarr/config.xml").write_text("changed since")
    _prepare(tmp_path)
    assert (configs / "sonarr/config.xml").read_text() == "changed since"
    assert json.loads((configs / "curatarr/together.json").read_text()) == keys


def test_a_drive_that_has_no_owners_is_no_problem(tmp_path, monkeypatch):
    def refuse(*_a, **_k):
        raise PermissionError

    monkeypatch.setattr(os, "chown", refuse)
    (tmp_path / "data").mkdir()
    together.prepare(tmp_path / "configs", tmp_path / "data", 12345, 12345)
    assert (tmp_path / "data/media/movies").is_dir()


def test_its_secret_key_is_the_one_it_made(tmp_path, monkeypatch):
    from curatarr.config import _secret_key

    (tmp_path / "data").mkdir()
    configs, _ = _prepare(tmp_path)
    made = json.loads((configs / "curatarr/together.json").read_text())["secret"]
    monkeypatch.setenv("CURATARR_DATA_DIR", str(configs / "curatarr"))
    monkeypatch.delenv("CURATARR_SECRET_KEY", raising=False)
    assert _secret_key() != made
    monkeypatch.setenv("CURATARR_TOGETHER", "true")
    assert _secret_key() == made
    monkeypatch.setenv("CURATARR_SECRET_KEY", "chosen by hand")
    assert _secret_key() == "chosen by hand"


def test_the_first_page_asks_for_a_name(everything):
    assert everything.get("/login").headers["Location"] == "/welcome"
    page = everything.get("/welcome").text
    assert 'autocomplete="new-password"' in page and "Create account" in page


def test_it_waits_for_the_apps_to_start(everything, monkeypatch):
    monkeypatch.setattr(together, "asleep", lambda: ["sonarr", "sabnzbd"])
    page = everything.get("/welcome")
    assert "Sonarr, SABnzbd" in page.text and page.headers["Refresh"] == "5"
    assert "<form method" not in page.text.split("<h1", 1)[1]


def test_the_account_is_made_once_and_signed_in(everything, monkeypatch):
    made = []
    monkeypatch.setattr(together, "create_account", lambda *a: made.append(a))
    monkeypatch.setattr("curatarr.together_routes.sign_in", lambda *a: made.append(a))
    wrong = everything.post("/welcome", data={"username": "Alex", "password": "short"})
    assert wrong.status_code == 422 and "8 characters" in wrong.text and not made
    assert 'value="Alex"' in wrong.text
    done = everything.post(
        "/welcome",
        data={"username": " Alex ", "password": "long enough"},
        headers={"Accept-Language": "fr-CA,fr;q=0.9"},
    )
    assert done.headers["Location"] == "/start"
    assert made[0] == ("Alex", "long enough", "fr", "CA") and made[1][0] == "Alex"

    monkeypatch.setattr(together, "is_new", lambda: False)
    late = everything.post(
        "/welcome", data={"username": "Eve", "password": "long enough"}
    )
    assert late.headers["Location"] == "/welcome" and len(made) == 2
    assert everything.get("/welcome").headers["Location"] == "/login"


def test_a_name_jellyfin_refuses_is_said(everything, monkeypatch):
    def refuse(*_a):
        raise IntegrationError("no", 400)

    monkeypatch.setattr(together, "create_account", refuse)
    page = everything.post(
        "/welcome", data={"username": "Al/ex", "password": "long enough"}
    )
    assert page.status_code == 422 and "take that name" in page.text


def test_other_installs_have_no_such_page(app):
    app.config["ALLOW_UNAUTHENTICATED"] = False
    client = app.test_client()
    assert client.get("/welcome").headers["Location"] == "/login"
    assert client.get("/login").status_code == 200
    data = {"username": "Eve", "password": "long enough"}
    assert client.post("/welcome", data=data).status_code == 303


class Jellyfin:
    """A Jellyfin that knows one administrator and keeps what it's given."""

    api_key = "jellyfin-key"
    base_url = together.ADDRESS["jellyfin"]
    keys, made = [], []

    def __init__(self, url, key):
        self.token = key

    def request(self, method, path, params=None, json=None, **_):
        assert self.token
        if path == "/Auth/Keys" and method == "POST":
            self.keys.append({"AppName": params["app"], "AccessToken": "made"})
        elif path == "/Auth/Keys":
            return {"Items": [{"AppName": "Other", "AccessToken": "no"}, *self.keys]}
        elif path == "/Library/VirtualFolders":
            self.made.append((params["name"], params["paths"]))
        return None

    def version(self):
        return "12.4"

    def libraries(self):
        return [{"Name": name} for name, _ in self.made]


def test_the_first_sign_in_makes_the_key(app, monkeypatch):
    monkeypatch.setattr(Jellyfin, "keys", [])
    monkeypatch.setattr(together, "JellyfinClient", Jellyfin)
    monkeypatch.setitem(
        __import__("curatarr.services").services.CLIENTS, "jellyfin", Jellyfin
    )
    signed_in = Jellyfin(together.ADDRESS["jellyfin"], "")
    together.keep_key(signed_in, "token")
    assert not db.session.query(Integration).count()  # not that kind of install
    app.config["TOGETHER"] = True
    together.keep_key(signed_in, "token")
    together.keep_key(signed_in, "token")
    row = db.session.query(Integration).one()
    assert decrypt_secret(row.secret_ref) == "made" and len(Jellyfin.keys) == 1


class Arr:
    def __init__(self):
        self.has = {"downloadclient": [], "notification": []}
        self.roots = []

    def providers(self, kind):
        return self.has[kind]

    def root_folders(self):
        return self.roots


def test_everything_is_introduced_once(app, monkeypatch):
    from curatarr import guided, usenet

    app.config["TOGETHER"] = True
    monkeypatch.setattr(Jellyfin, "made", [])
    apps = {"sonarr": Arr(), "radarr": Arr(), "jellyfin": Jellyfin("", "key")}
    connected = {"jellyfin"}
    monkeypatch.setattr(together, "client", apps.get)
    monkeypatch.setattr(together, "configured", lambda k: k in connected)
    monkeypatch.setattr(
        together, "save_integration", lambda k, url, key: connected.add(k)
    )
    monkeypatch.setattr(guided, "sabnzbd", lambda: object())
    monkeypatch.setattr(
        usenet,
        "connect_sabnzbd",
        lambda kind, arr, sab: arr.has["downloadclient"].append(kind),
    )
    monkeypatch.setattr(usenet, "add_folder", lambda arr, f: arr.roots.append(f))
    plugin = []
    monkeypatch.setattr(together, "add_plugin", lambda: plugin.append(1))
    told = []

    def notice(arr, kind, made, name, values):
        if len(told) == 1:
            told.append("failed")
            raise ValueError("It didn't answer.")
        told.append(values["apiKey"])
        arr.has[kind].append(name)

    monkeypatch.setattr(usenet, "save_provider", notice)
    together.connect_quietly()  # the last app wasn't ready
    assert not setting(together.DONE) and not plugin
    together.connect_quietly()
    together.connect_quietly()
    assert setting(together.DONE)
    assert setting("reconciliation_interval_seconds") == 600
    assert apps["sonarr"].roots == ["/data/media/tv"]
    assert apps["radarr"].has["downloadclient"] == ["radarr"]
    assert Jellyfin.made == [
        ("Shows", "/data/media/tv"),
        ("Movies", "/data/media/movies"),
    ]
    assert told == ["jellyfin-key", "failed", "jellyfin-key"]
    assert setting("chapter_options") == {"ollama_url": together.OLLAMA}


def test_the_plugin_is_put_in_jellyfin_once(app, monkeypatch):
    from curatarr import jellyfin_plugin

    asked = []

    def set_up(addresses, restart):
        asked.append((addresses, restart, bool(setting("webhook_token"))))
        if len(asked) == 1:
            raise IntegrationError("The download didn't work.")
        return "installed"

    monkeypatch.setattr(jellyfin_plugin, "set_up", set_up)
    set_setting(together.DONE, True)
    together.add_plugin()
    assert not asked  # not that kind of install
    app.config["TOGETHER"] = True
    with pytest.raises(IntegrationError):
        together.add_plugin()
    token = setting("webhook_token")
    together.add_plugin()
    together.add_plugin()  # someone who removes it isn't given it again
    assert asked == [(["http://web:8787"], False, True)] * 2
    assert setting("webhook_token") == token
    # Jellyfin is still looking through its new libraries: no restart yet.
    assert setting("jellyfin_plugin")["restart_when_idle"] is True


def test_a_notice_is_switched_on_for_changed_files():
    from curatarr.usenet import _made

    class App:
        def request(self, *_a):
            return [
                {
                    "implementation": "MediaBrowser",
                    "supportsOnDownload": True,
                    "supportsOnGrab": True,
                    "supportsOnUpgrade": False,
                    "fields": [{"name": "host"}],
                }
            ]

    made = _made(App(), "notification", "MediaBrowser", "Jellyfin", {"host": "jf"})
    assert made["onDownload"] is True
    assert "onGrab" not in made and "onUpgrade" not in made


def test_links_open_where_the_browser_can(app, monkeypatch):
    from curatarr.jellyfin_links import web_base

    db.session.add(Integration(kind="jellyfin", base_url="http://jellyfin:8096"))
    db.session.commit()
    with app.test_request_context("http://192.0.2.7:8787/"):
        assert web_base() == "http://jellyfin:8096"
    app.config["TOGETHER"] = True
    with app.test_request_context("http://192.0.2.7:8787/"):
        g.pop("jellyfin_web_base", None)  # kept for one page; a test is one page
        assert web_base() == "http://192.0.2.7:8096"


@pytest.mark.skipif(not shutil.which("pwsh"), reason="needs PowerShell")
@pytest.mark.parametrize(
    ("media", "saved"),
    [
        ("D:\\My Media\\", ["MEDIA='D:/My Media'"]),
        ("E:", ["MEDIA='E:/Media'"]),
        (
            "\\\\localhost\\media\\films",
            [
                "MEDIA=share",
                "SHARE='//127.0.0.1/media/films'",
                "SHARE_USER='alex'",
                "SHARE_PASSWORD='pa$$ word'",
            ],
        ),
    ],
)
def test_the_windows_script_writes_the_answers(tmp_path, media, saved):
    script = Path(__file__).parents[1] / "everything/setup.ps1"
    # Run again: the answers are replaced, what was added by hand stays.
    (tmp_path / ".env").write_text("MEDIA='F:/Old'\nEXTRAS=chapters-gpu\n")
    run = ["pwsh", "-NoProfile", "-File", str(script), "-OnlyWrite"]
    subprocess.run(
        [*run, "-Folder", str(tmp_path), "-Media", media],
        check=True,
        timeout=60,
        env=os.environ | {"SHARE_USER": "alex", "SHARE_PASSWORD": "pa$$ word"},
    )
    lines = (tmp_path / ".env").read_text().splitlines()
    assert [line for line in lines if not line.startswith("TZ=")] == [
        *saved,
        "EXTRAS=chapters-gpu",
    ]


def test_the_docker_file_shares_one_folder_and_opens_two_doors():
    text = (Path(__file__).parents[1] / "everything/compose.yaml").read_text()
    # A finished download can only be found where every app sees the same path.
    assert text.count("- ${MEDIA:-./media}:/data") == 6
    # Chapters, skip buttons and file checks need them.
    assert "EXTRAS: ${EXTRAS:-chapters}" in text
    assert '"8096:8096"' in text and ":8787" in text
    assert ":8989" not in text and ":7878" not in text and ":8080" not in text

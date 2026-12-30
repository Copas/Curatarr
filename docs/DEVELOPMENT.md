# Developing Curatarr

Everything here uses a source checkout. The database and posters it creates under `instance/` belong to the checkout only: a disposable development database, separate from any installation (see [Why install from a release](INSTALL.md#why-install-from-a-release)).

## Local development

Python 3.12 or newer is required.

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
export CURATARR_SECRET_KEY='replace-with-a-random-secret'
export CURATARR_DEMO_MODE=true          # synthetic data; never contacts real services
.venv/bin/flask --app curatarr db upgrade
.venv/bin/flask --app curatarr demo-seed
.venv/bin/python -m curatarr
```

The development server answers on this PC only (127.0.0.1:8787); set `CURATARR_HOST=0.0.0.0` to reach it from a phone or TV on the network. The installed service listens on every interface (`CURATARR_BIND`).

In a second shell, run the worker with `.venv/bin/flask --app curatarr worker`. The development server listens on port 8787.

### Keeping personal data out

The repository is public, and a name or path committed by mistake stays in GitHub's caches even after history is rewritten. Turn on the commit checks once per checkout (the same hooks also run ruff, the formatter check and the whole test suite before every commit, and refuse it if anything fails or isn't staged):

```bash
git config core.hooksPath scripts/git-hooks
mkdir -p ~/.config/curatarr-dev
$EDITOR ~/.config/curatarr-dev/private-words   # your household's names, server names, paths, addresses (~word: any capitals, inside longer words too)
```

One word or phrase per line, matched as a whole word with its capitals as written; lines starting with `#` are notes. The list stays outside the repository. Commits whose changes or message contain one of its words are refused, and so are commits under an email other than GitHub's private `…@users.noreply.github.com` one, and messages with AI co-author or session lines. `tests/test_no_personal_data.py`, part of the test suite, catches the generic kinds (home folders, private network addresses, real email addresses) for everyone.

## Demo mode

Demo mode uses synthetic adapters and never contacts private services. After creating the database, set `CURATARR_DEMO_MODE=true` and run `flask --app curatarr demo-seed`. Sign in as `demo-admin` with password `demo`, and enable `demo-viewer` from the household list to try that view. Home includes controls for playback, favorites, time and size changes, and simulated outages. Run `flask --app curatarr worker --once` or use Sync now on Home to evaluate the sample libraries.

## Tests

```bash
.venv/bin/pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Tests use synthetic media names and mocked integration boundaries. A few use real FFmpeg and MKVToolNix on generated files when those are installed, and skip otherwise. No real credentials or private media data belong in this repository.

Page checks in a real browser are opt-in locally: `CURATARR_BROWSER_CHECKS=1 .venv/bin/pytest tests/test_browser.py` starts a demo Curatarr on a scratch database and runs `tests/browser/*.mjs` in headless Chrome (about two minutes; needs Chrome or Chromium and Node 22 or newer). They check text contrast in light and dark, the theme following the device, parts of pages redrawn in place, the picture viewer, the security headers' effect, pages fitting a phone, and each page that does something of its own (guided setup, downloads, pick a copy and so on). GitHub runs them on every push. Run them after changing a template, `style.css` or a script, and add a check for anything new a page does.

PostgreSQL contention tests are opt-in: point `CURATARR_TEST_POSTGRES_URL` at an isolated, migrated test database and run `pytest tests/test_postgres_concurrency.py`. They skip during the normal SQLite run.

`tests/test_repository_hygiene.py` keeps the repository publishable (spec section 99). It fails if a tracked file is an `.env`, database, log, key or `instance/` file, is larger than 1 MB, or contains a private IPv4 address or 32-hex-character key. Run the full suite before every push.

## Configuration and records

Configuration comes from the environment; [`.env.example`](../.env.example) lists the variables. The database URL is read from `DATABASE_URL`. If it's unset, Curatarr uses SQLite at `instance/curatarr.db`, and poster snapshots go to `instance/posters/` (or `CURATARR_DATA_DIR`). Both are git-ignored local state. Before running migrations, downgrades or demo seeding for verification, point `DATABASE_URL` and `CURATARR_DATA_DIR` at a scratch location so your working database isn't modified. The test suite already uses temporary databases and data directories.

[IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md) tracks the current phase, open work, known issues and blockers. [docs/decisions/](decisions/) records design decisions. Update both alongside behaviour changes.

## Release checklist

Run against a scratch database (spec section 92):

```bash
export DATABASE_URL=sqlite:////tmp/curatarr-release.db CURATARR_DATA_DIR=/tmp/curatarr-release
export CURATARR_SECRET_KEY=$(openssl rand -hex 32)  # any will do: the database is thrown away
.venv/bin/pytest && .venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/flask --app curatarr db upgrade
.venv/bin/flask --app curatarr db check            # models match migrations
.venv/bin/flask --app curatarr db downgrade base
.venv/bin/flask --app curatarr db upgrade
```

Also build the release the way users install it, into scratch locations, and confirm the installed copy starts outside the checkout:

```bash
PREFIX=/tmp/c/opt CONFIG_DIR=/tmp/c/etc DATA_DIR=/tmp/c/data \
  SERVICE_USER=$(id -un) NO_SYSTEMD=1 ./scripts/install.sh
```

After changing `everything/` or `curatarr/together.py`, start the install of everything from nothing with `CURATARR_SOURCE` set to the checkout, and follow it until a file reaches Jellyfin.

Then start the app on a fresh database and in demo mode (`demo-seed`, `worker --once`), confirm `/health` and the main pages load. Move **Unreleased** in `CHANGELOG.md` into a dated `## X.Y.Z` section, bump the version in `pyproject.toml` and in the install instructions (README and `docs/INSTALL.md`), and push an annotated `vX.Y.Z` tag (`git tag -a vX.Y.Z -m "Curatarr X.Y.Z"`).

The Jellyfin plugin is released on its own, with `plugin-v…` tags: see [Releasing](../jellyfin-plugin/README.md#releasing) in its README. Its notes go in `CHANGELOG.md` under **Jellyfin plugin**, and its release workflow won't run without them.

GitHub runs the tests and linters on every push (`.github/workflows/tests.yml`), and the plugin's tests, with a check that its version has notes, when the plugin changes.

## Screenshots

The Home, To do, Pictures and phone images in `docs/images/` come from demo mode, dressed for the purpose: on a scratch database, run `db upgrade`, `demo-seed` and `worker --once` with `CURATARR_DEMO_MODE=true`, then `python scripts/stage_screenshots.py`, which gives some demo titles made-up names and posters, keeps a three-title review queue and adds one example of each problem. Capture at 1280 px wide (432 px for the phone) with a device scale of 1.25. The Care and Fun facts images need files and transcripts, which demo mode has none of: on another scratch database, `python scripts/stage_screenshots.py --library` adds a made-up library with invented counts.

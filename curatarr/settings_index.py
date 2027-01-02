"""Settings: its pages, what's on each, and how each stands now.

The front page (/settings/all) lists every setting under its page, with a box
that finds one by its name or by what it's about. Rules and automatic fixes
come from their own tables; cards are listed here, and a test compares the
list with the cards the pages have, so a new one can't be left out."""

from flask import url_for

# (card's id, its name, other words someone might look for)
CARDS = {
    "main.settings": [
        ("jellyfin", "Jellyfin", "address url api key server connect"),
        ("sonarr", "Sonarr", "address url api key tv connect"),
        ("radarr", "Radarr", "address url api key movies connect"),
        ("seerr", "Seerr", "address url api key requests overseerr jellyseerr"),
        ("webhook", "Jellyfin webhook", "token playback events"),
        ("jellyfin-plugin", "Curatarr plugin for Jellyfin", "address install roku"),
        ("api-key", "API key", "dashboard token other tools"),
        ("sync-schedule", "Sync schedule", "interval minutes hourly"),
        ("never-compress", "Never compress", "transcoder tdarr list"),
        ("compression-first", "Compression first", "transcoder tdarr space"),
        ("hidden-accounts", "Hidden Jellyfin accounts", "users privacy ignore"),
        ("household-access", "Household access", "users sign in who can keep"),
    ],
    "household": [
        ("requests", "Requests", "seerr hold until watched"),
        ("lists", "Added by an import list", "radarr lists grace"),
        ("rewatched", "Rewatched", "favourites cleanup order"),
        ("last-call", "Last call", "warning before unwatched films go"),
        ("seasonal", "Seasonal shelves", "halloween christmas holiday"),
        ("picks", "Picks for each person", "playlist recommendations"),
        ("leaving", "Leaving Soon collection", "jellyfin row"),
        (
            "this-week",
            "This Week collection",
            "news talk shows latest episodes jellyfin row",
        ),
        ("playlists", "Titles in playlists", "keep from cleanup"),
        ("posters", "Posters in your language", "foreign artwork tmdb"),
    ],
    "main.chapter_settings": [
        ("chapters", "Chapters", "smart chapters ollama names scenes"),
        ("subtitles", "Subtitles", "english generate whisper sync"),
        ("processing", "When to run", "new imports overnight hours schedule"),
        ("skip-markers", "Skip markers", "intro recap previously credits"),
        ("dubs", "English dubs", "language foreign audio"),
        ("compat-audio", "Playable audio", "ac3 aac dts truehd roku browser"),
        ("seek-repair", "Seeking on Roku", "skip rewind cues index"),
        ("subtitle-tracks", "Subtitle tracks", "remove other languages"),
        ("pace-rebuilds", "Jellyfin thumbnails", "trickplay scrubbing"),
        ("problems", "File problems", "burned in subtitles cut short broken"),
        ("performance", "Performance", "jobs at once cpu gpu speed viewers"),
        ("tools", "Paths & tools", "ffmpeg mkvtoolnix ollama whisper mapping"),
    ],
}


def _policy_entries(section):
    from .routes import POLICY_FIELDS, RULE_SECTIONS

    href = url_for("main.rules", section=section)
    return [
        (POLICY_FIELDS[key][0], f"{href}#rule-{key}", key.replace("_", " "))
        for key in RULE_SECTIONS[section][1]
    ]


def _cards(key, href):
    return [(name, f"{href}#{card}", words) for card, name, words in CARDS[key]]


def pages():
    """Every settings page in order: its name, icon, address, what it's for,
    how it stands, and its settings as (name, address, words to find it by)."""
    from . import autofix
    from .models import Integration
    from .policy import effective_policy, free_target_label
    from .routes import dry_run_by_library
    from .services import setting

    policy, _ = effective_policy("series", setting("global_policy", {}) or {}, {})
    connected = {row.kind for row in Integration.query if row.health_state == "healthy"}
    names = [k.title() for k in ("jellyfin", "sonarr", "radarr", "seerr")]
    up = [n for n in names if n.lower() in connected]
    missing = [n for n in names[:3] if n.lower() not in connected]
    keeps = {
        "first_n_episodes": f"first {policy['minimum_episodes']} episodes",
        "season_1": "first season",
        "entire_series": "every episode",
    }[policy["minimum_mode"]]
    split = dry_run_by_library()
    dry, live = len(split["dry_run"]), len(split["deleting"])
    on = sum(bool(value) for value in autofix.enabled().values())
    settings, care = url_for("main.settings"), url_for("main.chapter_settings")
    household = url_for("main.rules", section="household")
    automatic = url_for("main.rules", section="automatic")
    return [
        {
            "name": "Connections",
            "icon": "settings",
            "href": settings,
            "about": "Jellyfin, Sonarr, Radarr and Seerr, and who may use Curatarr.",
            "now": f"Not connected: {', '.join(missing)}"
            if missing
            else f"Connected: {', '.join(up)}",
            "wrong": bool(missing),
            "entries": _cards("main.settings", settings),
        },
        {
            "name": "Downloads",
            "icon": "library",
            "href": url_for("main.rules", section="acquisition"),
            "about": "What each show always keeps, and what's fetched next.",
            "now": f"Each show keeps its {keeps}"
            + (", and a season ahead" if policy["keep_one_season_ahead"] else ""),
            "entries": _policy_entries("acquisition"),
        },
        {
            "name": "Cleanup",
            "icon": "shield",
            "href": url_for("main.rules", section="retention"),
            "about": "When titles go, how much notice they get, and a way to test it.",
            "now": (
                "Not allowed to delete files"
                if not live
                else "Allowed to delete files"
                if not dry
                else f"Allowed to delete files in {live} of {dry + live} libraries"
            )
            + (
                f" · keeps {free_target_label(policy)}"
                if policy["free_space_enabled"]
                else ""
            ),
            "entries": [
                *_policy_entries("retention"),
                (
                    "What goes first",
                    url_for("main.first_to_go"),
                    "keep longer sooner rules points score director list genre order",
                ),
                (
                    "Test cleanup",
                    url_for("main.cleanup_preview"),
                    "test try simulate preview dry run pretend full disk what would go",
                ),
            ],
        },
        {
            "name": "Household",
            "icon": "heart",
            "href": household,
            "about": "What people here ask for and love, and what they see.",
            "entries": _cards("household", household),
        },
        {
            "name": "Automatic",
            "icon": "progress",
            "href": automatic,
            "about": "Fixes Curatarr makes by itself instead of asking.",
            "now": f"{on} of {len(autofix.KINDS)} on",
            "entries": [
                (autofix.SHORT[kind], f"{automatic}#fix-{kind}", label)
                for kind, label in autofix.KINDS.items()
            ],
        },
        {
            "name": "Care",
            "icon": "enhance",
            "href": care,
            "about": "Chapters, subtitles, skip markers, audio and file checks.",
            "entries": _cards("main.chapter_settings", care),
        },
        {
            "name": "System",
            "icon": "gauge",
            "href": url_for("main.operations"),
            "about": "Health, recent errors and the first-run checklist.",
            "entries": [
                ("Health and errors", url_for("main.operations"), "operations worker"),
                (
                    "Does it all work?",
                    url_for("main.works_page"),
                    "check test problem search download folder indexer connection",
                ),
                (
                    "Guided setup",
                    url_for("main.guided_start"),
                    "start first run usenet provider indexer sabnzbd folder",
                ),
                (
                    "Setup checklist",
                    url_for("main.setup"),
                    "first run libraries dry run",
                ),
            ],
        },
    ]


def find(found, query):
    """The pages with only the settings that have every word asked for."""
    words = query.lower().split()
    shown = []
    for page in found:
        entries = [
            entry
            for entry in page["entries"]
            if all(w in f"{entry[0]} {entry[2]} {page['name']}".lower() for w in words)
        ]
        if entries:
            shown.append({**page, "entries": entries})
    return shown

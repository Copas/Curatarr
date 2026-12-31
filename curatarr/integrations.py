"""Bounded HTTP adapters for the three external applications."""

import base64
import ipaddress
import logging
import re
import time
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _package_version
from urllib.parse import urlparse

import requests

from .observability import increment, log_operation

try:  # sent to Jellyfin with every request, as the app's version
    _VERSION = _package_version("curatarr")
except PackageNotFoundError:  # running from a checkout that isn't installed
    _VERSION = "dev"


class IntegrationError(RuntimeError):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def _gone_is_fine(delete):
    """A delete answered "not found" has nothing left to do: an earlier try
    that timed out may have finished after all. Retrying it as a failure kept
    a replace going round, blocklisting each new copy as it was grabbed."""
    try:
        return delete()
    except IntegrationError as exc:
        if exc.status_code == 404:
            return None
        raise


def normalized_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("A valid HTTP(S) integration URL is required")
    if parsed.query or parsed.fragment:
        raise ValueError("Integration URLs may not include a query or fragment")
    # Loopback, LAN, and public hosts are all valid deployment choices. Reject
    # addresses that can never be an ordinary server destination.
    try:
        address = ipaddress.ip_address(parsed.hostname)
        if address.is_multicast or address.is_unspecified or address.is_link_local:
            raise ValueError("Invalid integration address")
    except ValueError as exc:
        if str(exc) == "Invalid integration address":
            raise
    return value.strip().rstrip("/")


class Client:
    def __init__(self, base_url: str, api_key: str, session=None):
        self.base_url = normalized_url(base_url)
        self.api_key = api_key
        self.session = session or requests.Session()

    def request(
        self,
        method: str,
        path: str,
        *,
        params=None,
        json=None,
        data=None,
        headers=None,
        destructive=False,
        read_timeout=None,
        attempts=None,
    ):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Integration path must be relative to configured host")
        timeout = (5, read_timeout or (60 if destructive else 30))
        attempts = attempts or (3 if method.upper() == "GET" else 1)
        integration = type(self).__name__.removesuffix("Client").lower()
        started = time.monotonic()
        for attempt in range(attempts):
            try:
                response = self.session.request(
                    method,
                    self.base_url + path,
                    params=params,
                    json=json,
                    data=data,
                    headers=self.headers() | (headers or {}),
                    timeout=timeout,
                )
                response.raise_for_status()
                break
            except requests.RequestException as exc:
                # Requests exception strings can include URLs and credentials.
                status_code = (
                    exc.response.status_code if exc.response is not None else None
                )
                if attempt + 1 == attempts or (
                    status_code and 400 <= status_code < 500
                ):
                    increment(f"external_api_failures.{integration}")
                    log_operation(
                        f"{method.upper()} {path}",
                        "error",
                        level=logging.WARNING,
                        integration=integration,
                        status_code=status_code,
                        duration_ms=round((time.monotonic() - started) * 1000),
                    )
                    raise IntegrationError(
                        f"{type(self).__name__} {method} {path} failed", status_code
                    ) from exc
                time.sleep(0.25 * 2**attempt)
        log_operation(
            f"{method.upper()} {path}",
            "ok",
            level=logging.DEBUG if method.upper() == "GET" else logging.INFO,
            integration=integration,
            status_code=getattr(response, "status_code", None),
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        if not response.content:
            return None
        if response.headers.get("Content-Type", "").startswith("image/"):
            return response.content
        try:
            return response.json()
        except ValueError:
            return response.content

    def headers(self) -> dict:
        return {"X-Api-Key": self.api_key}

    def health(self):
        return self.request("GET", self.status_path)

    def version(self):
        status = self.health()
        if not isinstance(status, dict):
            raise IntegrationError("Integration health response is invalid")
        return status.get("Version") or status.get("version")


class JellyfinClient(Client):
    status_path = "/System/Info"

    def headers(self):
        # Jellyfin 12.1 rejects a bare X-Emby-Token header (401 even on
        # /System/Info); the key must be sent in the MediaBrowser Authorization
        # scheme. Sign-in can happen before an API key exists (first run).
        if not self.api_key:
            return {}
        return self._client_header("curatarr-server", self.api_key)

    @staticmethod
    def _client_header(device_id, token=None):
        value = (
            f'MediaBrowser Client="Curatarr", Device="Curatarr", '
            f'DeviceId="{device_id}", Version="{_VERSION}"'
        )
        if token:
            value += f', Token="{token}"'
        return {"Authorization": value, "X-Emby-Authorization": value}

    def authenticate(self, username, password, device_id):
        """Verify a user's own credentials; returns Jellyfin's user and token."""
        return self.request(
            "POST",
            "/Users/AuthenticateByName",
            json={"Username": username, "Pw": password},
            headers=self._client_header(device_id),
        )

    def end_session(self, token, device_id):
        """Revoke the access token created by authenticate()."""
        return self.request(
            "POST",
            "/Sessions/Logout",
            headers=self._client_header(device_id, token),
        )

    def user(self, user_id):
        return self.request("GET", f"/Users/{user_id}")

    def users(self):
        return self.request("GET", "/Users")

    def devices(self):
        """Every device that has signed in: its app, last user and activity."""
        return self.request("GET", "/Devices")

    def next_up(self, user_id, limit=100):
        """The next episode of each show the user is watching."""
        data = self.request(
            "GET",
            "/Shows/NextUp",
            params={"userId": user_id, "limit": limit, "enableResumable": "true"},
        )
        return (data or {}).get("Items") or []

    def resume(self, user_id, limit=50, fields=None):
        """Films and episodes the user stopped partway through."""
        params = {"limit": limit, "includeItemTypes": "Movie,Episode"}
        if fields:
            params["fields"] = fields
        data = self.request("GET", f"/Users/{user_id}/Items/Resume", params=params)
        return (data or {}).get("Items") or []

    def media_segments(self, item_id):
        """Jellyfin's media segments for an item (Intro, Outro for credits, …)."""
        data = self.request("GET", f"/MediaSegments/{item_id}")
        return (data or {}).get("Items") or []

    def libraries(self):
        return self.request("GET", "/Library/VirtualFolders")

    def item(self, item_id):
        """One item with its provider IDs and image tags.

        Uses the item list filtered by id: since Jellyfin 12.2, GET /Items/{id}
        with an API key and no user fails ("Guid can't be empty"), which blocked
        every deletion check and artwork update.
        """
        data = self.request(
            "GET", "/Items", params={"Ids": item_id, "Fields": "ProviderIds"}
        )
        items = data.get("Items") if isinstance(data, dict) else None
        if not items:
            raise IntegrationError("Jellyfin item not found", status_code=404)
        return items[0]

    def items(self, parent_id=None, start=0, limit=100):
        params = {
            "Recursive": "true",
            # Jellyfin otherwise lists a collection (e.g. a SmartLists box set)
            # in place of its member movies, hiding most of a movie library.
            "CollapseBoxSetItems": "false",
            "StartIndex": start,
            "Limit": limit,
            "Fields": "ProviderIds,DateCreated,MediaSources",
        }
        if parent_id:
            params["ParentId"] = parent_id
        return self.request("GET", "/Items", params=params)

    def user_items(self, user_id, parent_id=None, start=0, limit=100):
        params = {
            "Recursive": "true",
            "CollapseBoxSetItems": "false",
            "StartIndex": start,
            "Limit": limit,
            "Fields": "ProviderIds,DateCreated",
        }
        if parent_id:
            params["ParentId"] = parent_id
        return self.request("GET", f"/Users/{user_id}/Items", params=params)

    def items_trickplay(self, item_ids):
        """Items with their scrubbing thumbnail sets ("Trickplay", empty when
        Jellyfin has none)."""
        data = self.request(
            "GET", "/Items", params={"Ids": ",".join(item_ids), "Fields": "Trickplay"}
        )
        return (data or {}).get("Items") or []

    def image(self, item_id, kind="Primary", max_width=None):
        """One of an item's images: Primary (poster), Thumb (the wide card),
        or Backdrop (its first one). With ``max_width``, a JPEG Jellyfin has
        scaled down (for showing on a page; the full size is for editing)."""
        params = (
            {"maxWidth": int(max_width), "quality": 85, "format": "Jpg"}
            if max_width
            else None
        )
        return self.request(
            "GET", f"/Items/{item_id}/Images/{_image_path(kind)}", params=params
        )

    def user_image(self, user_id):
        """An account's profile picture (Jellyfin answers 404 when it has none)."""
        return self.request("GET", "/UserImage", params={"userId": user_id})

    def image_list(self, item_id):
        """Every image an item has, with its type, index and tag."""
        return self.request("GET", f"/Items/{item_id}/Images") or []

    def image_at(self, item_id, kind, index, max_width=None):
        params = {"maxWidth": max_width} if max_width else None
        return self.request(
            "GET", f"/Items/{item_id}/Images/{kind}/{index}", params=params
        )

    def delete_image(self, item_id, kind, index):
        return self.request(
            "DELETE", f"/Items/{item_id}/Images/{kind}/{index}", destructive=True
        )

    def move_image(self, item_id, kind, index, new_index):
        return self.request(
            "POST",
            f"/Items/{item_id}/Images/{kind}/{index}/Index",
            params={"newIndex": new_index},
        )

    def put_image(self, item_id, image_bytes, kind="Primary", mimetype="image/jpeg"):
        return self.request(
            "POST",
            f"/Items/{item_id}/Images/{_image_path(kind)}",
            data=base64.b64encode(image_bytes).decode("ascii"),
            headers={"Content-Type": mimetype},
        )

    def configuration(self):
        return self.request("GET", "/System/Configuration")

    def titles_with_posters(self, start=0, limit=200):
        """Every film and show, with ImageTags (a picture's tag changes when
        the picture does: the poster, wide tile and logo) and PremiereDate.

        CollapseBoxSetItems=false: asked for everything, Jellyfin otherwise
        folds the films in a collection into the collection; it listed 851
        of 1,981 titles."""
        data = self.request(
            "GET",
            "/Items",
            params={
                "Recursive": "true",
                "CollapseBoxSetItems": "false",
                "IncludeItemTypes": "Movie,Series",
                "Fields": "PremiereDate",
                "EnableImageTypes": "Primary,Thumb,Logo",
                "StartIndex": start,
                "Limit": limit,
            },
        )
        return data or {}

    def directors(self, text) -> list[str]:
        """Names of directors in the library matching some of a name."""
        data = self.request(
            "GET",
            "/Persons",
            params={"searchTerm": text, "personTypes": "Director", "limit": 20},
        )
        return [p["Name"] for p in (data or {}).get("Items") or [] if p.get("Name")]

    def directed_by(self, name) -> list[str]:
        """Ids of the films and shows a person directed (their exact name)."""
        data = self.request(
            "GET",
            "/Items",
            params={
                "Recursive": "true",
                "CollapseBoxSetItems": "false",
                "IncludeItemTypes": "Movie,Series",
                "Person": name,
                "PersonTypes": "Director",
                "Limit": 1000,
            },
        )
        return [i["Id"] for i in (data or {}).get("Items") or []]

    def remote_images(self, item_id, kind="Primary"):
        """The pictures its metadata providers offer, in every language, in
        Jellyfin's order of preference (the metadata language first)."""
        data = self.request(
            "GET",
            f"/Items/{item_id}/RemoteImages",
            params={"Type": kind, "IncludeAllLanguages": "true"},
        )
        return (data or {}).get("Images") or []

    def download_remote_image(self, item_id, image, kind="Primary"):
        """Make one of ``remote_images`` the item's picture."""
        return self.request(
            "POST",
            f"/Items/{item_id}/RemoteImages/Download",
            params={
                "Type": kind,
                "ImageUrl": image["Url"],
                "ProviderName": image.get("ProviderName") or "",
            },
        )

    def item_details(self, item_ids):
        """Year, genres and plot of several items, for writing about them."""
        found = []
        ids = list(item_ids)
        for start in range(0, len(ids), 100):
            data = self.request(
                "GET",
                "/Items",
                params={
                    "Ids": ",".join(ids[start : start + 100]),
                    "Fields": "Overview,Genres,ProductionYear",
                },
            )
            found.extend((data or {}).get("Items") or [])
        return found

    def item_about(self, item_id) -> dict:
        """What a title is: its plot, genres, ratings, length, tagline and
        studios, for its page in Curatarr."""
        data = self.request(
            "GET",
            "/Items",
            params={
                "Ids": item_id,
                "Fields": "Overview,Genres,ProductionYear,OfficialRating,"
                "CommunityRating,RunTimeTicks,Taglines,Studios,PremiereDate,"
                "EndDate,Status,ChildCount",
            },
        )
        items = (data or {}).get("Items") if isinstance(data, dict) else None
        return items[0] if items else {}

    def user_data(self, user_id, item_id) -> dict:
        """One account's play state for an item (Played, LastPlayedDate…)."""
        data = self.request(
            "GET",
            "/Items",
            params={"Ids": item_id, "userId": user_id, "Fields": "UserData"},
        )
        items = data.get("Items") if isinstance(data, dict) else None
        return (items[0].get("UserData") or {}) if items else {}

    def mark_played(self, user_id, item_id):
        return self.request("POST", f"/Users/{user_id}/PlayedItems/{item_id}")

    def activity_log(self, since, limit=3000) -> list[dict]:
        """Jellyfin's activity log since a time, newest first: playback
        started and stopped, sign-ins… (an administrator's API key)."""
        rows, start, page_size = [], 0, 500
        while start < limit:
            page = self.request(
                "GET",
                "/System/ActivityLog/Entries",
                params={
                    "startIndex": start,
                    "limit": page_size,
                    "minDate": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "hasUserId": "true",
                },
            )
            items = (page or {}).get("Items") or [] if isinstance(page, dict) else []
            rows.extend(items)
            if len(items) < page_size:
                break
            start += page_size
        return rows

    def played(self, user_id, item_ids) -> set[str]:
        """Which of these items the account has watched (Jellyfin's Played)."""
        found, ids = set(), list(item_ids)
        for start in range(0, len(ids), 100):
            data = self.request(
                "GET",
                "/Items",
                params={
                    "Ids": ",".join(ids[start : start + 100]),
                    "userId": user_id,
                    "Fields": "UserData",
                },
            )
            for item in (
                (data or {}).get("Items") or [] if isinstance(data, dict) else []
            ):
                if (item.get("UserData") or {}).get("Played"):
                    found.add(str(item.get("Id")))
        return found

    def sessions(self):
        return self.request("GET", "/Sessions")

    def plugins(self):
        return self.request("GET", "/Plugins") or []

    def repositories(self):
        return self.request("GET", "/Repositories") or []

    def packages(self):
        """Jellyfin's plugin catalogue, from the repositories it lists."""
        return self.request("GET", "/Packages") or []

    def set_repositories(self, repositories):
        """Jellyfin replaces its whole list of plugin repositories."""
        return self.request("POST", "/Repositories", json=repositories)

    def install_package(self, name, guid, repository_url):
        return self.request(
            "POST",
            f"/Packages/Installed/{name}",
            params={"assemblyGuid": guid, "repositoryUrl": repository_url},
        )

    def plugin_configuration(self, plugin_id):
        return self.request("GET", f"/Plugins/{plugin_id}/Configuration") or {}

    def set_plugin_configuration(self, plugin_id, configuration):
        return self.request(
            "POST", f"/Plugins/{plugin_id}/Configuration", json=configuration
        )

    def restart(self):
        return self.request("POST", "/System/Restart")

    def test_plugin(self, url, token):
        """The Curatarr plugin's Test: can Jellyfin reach Curatarr at this
        address with this token? {"Ok": bool, "Message": str}."""
        return (
            self.request("POST", "/Curatarr/Test", json={"Url": url, "Token": token})
            or {}
        )

    def unplayed_movies(self, user_id):
        """Films this user can see (their libraries and parental rating) and
        hasn't played, with genres, rating and resume position."""
        found, start = [], 0
        while True:
            page = self.request(
                "GET",
                f"/Users/{user_id}/Items",
                params={
                    "IncludeItemTypes": "Movie",
                    "Recursive": "true",
                    "CollapseBoxSetItems": "false",  # see titles_with_posters
                    "IsPlayed": "false",
                    "Fields": "Genres,CommunityRating",
                    "EnableUserData": "true",
                    "StartIndex": start,
                    "Limit": 500,
                },
            )
            items = (page or {}).get("Items") or []
            found += items
            if len(items) < 500:
                return found
            start += 500

    def create_playlist(self, name, user_id, item_ids):
        """A private playlist of these items owned by the user; returns its id."""
        data = self.request(
            "POST",
            "/Playlists",
            json={
                "Name": name,
                "Ids": list(item_ids),
                "UserId": user_id,
                "MediaType": "Video",
                "IsPublic": False,
            },
        )
        return (data or {}).get("Id")

    def playlists(self):
        """Every playlist in the library, whoever owns it (Id, Name)."""
        data = self.request(
            "GET",
            "/Items",
            params={"IncludeItemTypes": "Playlist", "Recursive": "true"},
        )
        return (data or {}).get("Items") or []

    def playlist_items(self, playlist_id, user_id):
        """The playlist's items with this user's play state, or None when the
        playlist no longer exists."""
        try:
            data = self.request(
                "GET",
                f"/Playlists/{playlist_id}/Items",
                params={"userId": user_id, "EnableUserData": "true"},
            )
        except IntegrationError as exc:
            if getattr(exc, "status_code", None) == 404:
                return None
            raise
        return (data or {}).get("Items") or []

    PLAYLIST_BATCH = 100  # ids per request: they go in the address

    def set_playlist(self, playlist_id, item_ids, user_id):
        """Replace what a playlist holds: its entries removed, then these
        added in order.

        Not POST /Playlists/{id}, which takes the whole list at once: Jellyfin
        12.4 answers 400 to it (and to reading the playlist) for an API key,
        with or without the user named, so the playlists stopped updating.
        Its item calls work with a key."""
        items = self.playlist_items(playlist_id, user_id) or []
        entries = [i["PlaylistItemId"] for i in items if i.get("PlaylistItemId")]
        for start in range(0, len(entries), self.PLAYLIST_BATCH):
            self.request(
                "DELETE",
                f"/Playlists/{playlist_id}/Items",
                params={
                    "entryIds": ",".join(entries[start : start + self.PLAYLIST_BATCH])
                },
            )
        ids = list(item_ids)
        for start in range(0, len(ids), self.PLAYLIST_BATCH):
            self.request(
                "POST",
                f"/Playlists/{playlist_id}/Items",
                params={
                    "ids": ",".join(ids[start : start + self.PLAYLIST_BATCH]),
                    "userId": user_id,
                },
            )

    def delete_item(self, item_id):
        return self.request("DELETE", f"/Items/{item_id}", destructive=True)

    def create_collection(self, name, item_ids):
        """A new collection holding these items; returns its id."""
        data = self.request(
            "POST", "/Collections", params={"Name": name, "Ids": ",".join(item_ids)}
        )
        return (data or {}).get("Id")

    def collection_exists(self, collection_id):
        data = self.request("GET", "/Items", params={"Ids": collection_id})
        return bool((data or {}).get("Items"))

    def collection_items(self, collection_id):
        # Recursive is what makes an API key (no user) see a collection's
        # titles; the types keep a show's seasons and episodes out.
        data = self.request(
            "GET",
            "/Items",
            params={
                "ParentId": collection_id,
                "Recursive": "true",
                "IncludeItemTypes": "Movie,Series",
            },
        )
        return [item["Id"] for item in (data or {}).get("Items") or []]

    def add_to_collection(self, collection_id, item_ids):
        return self.request(
            "POST",
            f"/Collections/{collection_id}/Items",
            params={"Ids": ",".join(item_ids)},
        )

    def remove_from_collection(self, collection_id, item_ids):
        return self.request(
            "DELETE",
            f"/Collections/{collection_id}/Items",
            params={"Ids": ",".join(item_ids)},
        )

    def scan_libraries(self):
        """Look for new files in every library."""
        return self.request("POST", "/Library/Refresh")

    def refresh_images(self, item_id):
        """Download an item's artwork afresh from its metadata providers."""
        return self.request(
            "POST",
            f"/Items/{item_id}/Refresh",
            params={
                "MetadataRefreshMode": "Default",
                "ImageRefreshMode": "FullRefresh",
                "ReplaceAllMetadata": "false",
                "ReplaceAllImages": "true",
            },
        )

    def paths(self, item_ids):
        """{item id: its path as Jellyfin sees it} (often not Curatarr's path:
        Jellyfin may mount the library elsewhere)."""
        data = self.request(
            "GET", "/Items", params={"Ids": ",".join(item_ids), "Fields": "Path"}
        )
        items = data.get("Items") if isinstance(data, dict) else None
        return {i["Id"]: i["Path"] for i in items or [] if i.get("Path")}

    def files_deleted(self, paths):
        """Tell Jellyfin these files or folders are gone, as Radarr's and
        Sonarr's own Jellyfin connection does, so it drops their items now
        rather than at its next library scan."""
        return self.request(
            "POST",
            "/Library/Media/Updated",
            json={"Updates": [{"Path": p, "UpdateType": "Deleted"} for p in paths]},
        )

    def run_task(self, key) -> bool:
        """Start one of Jellyfin's scheduled tasks now, by its key
        ("TaskExtractMediaSegments"); False when there's no such task."""
        for task in self.request("GET", "/ScheduledTasks") or []:
            if task.get("Key") == key:
                if task.get("State") != "Running":
                    self.request("POST", f"/ScheduledTasks/Running/{task['Id']}")
                return True
        return False

    def refresh_item(self, item_id):
        """Re-read one item's file so Jellyfin picks up changed chapters.

        A default refresh re-probes media whose file changed and keeps edited
        metadata and images; it does not touch the rest of the library.
        """
        return self.request(
            "POST",
            f"/Items/{item_id}/Refresh",
            params={
                "MetadataRefreshMode": "Default",
                "ImageRefreshMode": "Default",
                "ReplaceAllMetadata": "false",
                "ReplaceAllImages": "false",
            },
        )


def _image_path(kind):
    return "Backdrop/0" if kind == "Backdrop" else kind


class IntroSkipper:
    """The Intro Skipper plugin's segment API, reached through Jellyfin.

    Recaps Curatarr finds are added as user segments, which the plugin's own
    analysis leaves alone; removing one only hides it (it can be restored).
    """

    def __init__(self, jellyfin: "JellyfinClient"):
        self.jellyfin = jellyfin

    def segments(self, item_id) -> list[dict] | None:
        """The item's segments, or None when the plugin isn't installed."""
        try:
            response = self.jellyfin.request("GET", f"/Episode/{item_id}/Segments")
        except IntegrationError as exc:
            if exc.status_code == 404:
                return None
            raise
        return response or []

    def add(self, item_id, kind: str, start: float, end: float) -> str:
        """Add a user segment ("Recap", "Preview", …); returns its id."""
        created = self.jellyfin.request(
            "POST",
            f"/Episode/{item_id}/Segments",
            json={"Type": kind, "Start": round(start, 3), "End": round(end, 3)},
        )
        return created["Id"]

    def restore(self, item_id, segment_id):
        """Bring back a segment that was hidden."""
        self.jellyfin.request(
            "POST", f"/Episode/{item_id}/Segments/{segment_id}/Restore"
        )

    def hide(self, item_id, segment_id):
        """Hide a segment; one the plugin no longer has counts as hidden (it
        hid it already, or its own analysis replaced it)."""
        _gone_is_fine(
            lambda: self.jellyfin.request(
                "DELETE", f"/Episode/{item_id}/Segments/{segment_id}", destructive=True
            )
        )


def release_pattern(title):
    """A release's name as an ignore pattern for Radarr or Sonarr, matching it
    however an indexer writes it: another indexer has the same upload as
    "Film 2026 1080p" where this one had "Film.2026.1080p", and a blocklist
    entry only covers the indexer it was grabbed from."""
    words = [w for w in re.split(r"[ ._\-]+", str(title).strip()) if w]
    return "/^" + r"[ ._\-]+".join(re.escape(w) for w in words) + r"(?![a-z0-9])/i"


def ignore_replaced(client, item_path, item_id, title, media_title):
    """Keep a replaced release out for good, on every indexer."""
    if title:
        _ignore_releases(
            client,
            item_path,
            f"curatarr-replaced-{item_id}",
            release_pattern(title),
            f"Curatarr: copies of {media_title} already replaced",
        )


def _ignore_releases(client, item_path, label, pattern, name):
    """Ignore releases matching `pattern` for one series or film only: a release
    profile limited to a tag that only that item gets."""
    tags = client.request("GET", "/api/v3/tag")
    tag = next((t for t in tags if t.get("label") == label), None) or client.request(
        "POST", "/api/v3/tag", json={"label": label}
    )
    profiles = client.request("GET", "/api/v3/releaseprofile")
    profile = next((p for p in profiles if tag["id"] in (p.get("tags") or [])), None)
    if profile is None:
        client.request(
            "POST",
            "/api/v3/releaseprofile",
            json={
                "name": name,
                "enabled": True,
                "required": [],
                "ignored": [pattern],
                "indexerId": 0,
                "tags": [tag["id"]],
            },
        )
    elif pattern not in (profile.get("ignored") or []):
        profile["ignored"] = [*(profile.get("ignored") or []), pattern]
        client.request("PUT", f"/api/v3/releaseprofile/{profile['id']}", json=profile)
    item = client.request("GET", item_path)
    if tag["id"] not in (item.get("tags") or []):
        item["tags"] = [*(item.get("tags") or []), tag["id"]]
        client.request("PUT", item_path, json=item)


class ArrClient(Client):
    """What Sonarr and Radarr do the same way."""

    def providers(self, kind):
        """The search sites ("indexer") or download apps ("downloadclient")."""
        return self.request("GET", f"/api/v3/{kind}")

    def test_all(self, kind):
        """Have it test those that are switched on, as its Test All button does.
        It answers 400 when any fails, with the same list of results."""
        try:
            return self.request(
                "POST", f"/api/v3/{kind}/testall", json={}, read_timeout=90
            )
        except IntegrationError as exc:
            response = getattr(exc.__cause__, "response", None)
            if exc.status_code != 400 or response is None:
                raise
            try:
                results = response.json()
            except ValueError:
                results = None
            if not isinstance(results, list):
                raise
            return results

    def missing(self):
        """Everything it's looking for: wanted, and not here. In one page."""
        page = self.request(
            "GET",
            "/api/v3/wanted/missing",
            params={
                "page": 1,
                "pageSize": 10000,
                "monitored": "true",
                "includeSeries": "true",
            },
            read_timeout=20,
            attempts=1,
        )
        return (page or {}).get("records") or []

    def warnings(self):
        """What it warns about on its own System page."""
        return self.request("GET", "/api/v3/health")

    def download_handling(self):
        return self.request("GET", "/api/v3/config/downloadclient")

    def save_download_handling(self, config):
        return self.request(
            "PUT", f"/api/v3/config/downloadclient/{config['id']}", json=config
        )

    def manual_import(self, download_id):
        """The files of a finished download, as Manual Import would list them."""
        return self.request(
            "GET",
            "/api/v3/manualimport",
            params={"downloadId": download_id, "filterExistingFiles": "false"},
            read_timeout=120,
        )

    def grab(self, release):
        """Download one release from a search, as interactive search does."""
        return self.request(
            "POST",
            "/api/v3/release",
            json={"guid": release["guid"], "indexerId": release["indexerId"]},
        )

    def command(self, name, wait_seconds=0, **fields):
        """Start a command; with ``wait_seconds``, wait for it to finish
        (its last state, with status "timeout" if it didn't)."""
        state = self.request(
            "POST", "/api/v3/command", json={"name": name, **fields}, destructive=True
        )
        deadline = time.monotonic() + wait_seconds
        while (
            wait_seconds
            and isinstance(state, dict)
            and str(state.get("status", "")).lower()
            not in {"completed", "failed", "aborted", "cancelled", "orphaned"}
        ):
            if time.monotonic() >= deadline:
                return {**state, "status": "timeout"}
            time.sleep(1)
            state = self.request("GET", f"/api/v3/command/{state['id']}")
        return state


class SonarrClient(ArrClient):
    status_path = "/api/v3/system/status"

    def series(self):
        return self.request("GET", "/api/v3/series")

    def one_series(self, series_id):
        return self.request("GET", f"/api/v3/series/{series_id}")

    def add_series(self, series):
        return self.request("POST", "/api/v3/series", json=series)

    def lookup(self, text):
        """Titles matching a name (or "tvdb:123"), those it has included."""
        return self.request(
            "GET", "/api/v3/series/lookup", params={"term": text}, attempts=1
        )

    def quality_profiles(self):
        return self.request("GET", "/api/v3/qualityprofile")

    def root_folders(self):
        return self.request("GET", "/api/v3/rootfolder")

    def save_import_list(self, entry):
        """forceSave: without it the list is fetched as a test first, and a
        site that's down would stop someone turning its list off."""
        return self.request(
            "PUT",
            f"/api/v3/importlist/{entry['id']}",
            params={"forceSave": "true"},
            json=entry,
        )

    def import_lists(self):
        return self.request("GET", "/api/v3/importlist")

    def episodes(self, series_id):
        return self.request("GET", "/api/v3/episode", params={"seriesId": series_id})

    def episode_files(self, series_id):
        return self.request(
            "GET", "/api/v3/episodefile", params={"seriesId": series_id}
        )

    def queue(self):
        return self.request("GET", "/api/v3/queue/details")

    def queue_records(self, quick=False):
        """Current downloads, including import warnings and episode details.
        ``quick``: one short try, for a page that's waiting on the answer."""
        page = self.request(
            "GET",
            "/api/v3/queue",
            read_timeout=5 if quick else None,
            attempts=1 if quick else None,
            params={
                "page": 1,
                "pageSize": 1000,
                "includeUnknownSeriesItems": "true",
                "includeEpisode": "true",
                "includeSeries": "true",
            },
        )
        if page.get("totalRecords", 0) > len(page.get("records", [])):
            raise IntegrationError("Sonarr queue is too large to review safely")
        return page.get("records", [])

    def delete_series(self, series_id):
        """Remove a show and its files; an import-list exclusion keeps lists
        from adding it back."""
        return self.request(
            "DELETE",
            f"/api/v3/series/{series_id}",
            params={"deleteFiles": "true", "addImportListExclusion": "true"},
            destructive=True,
        )

    def cancel_download(self, queue_id):
        """Stop a download and delete its files; the release isn't refused."""
        return self.request(
            "DELETE",
            f"/api/v3/queue/{queue_id}",
            params={
                "removeFromClient": "true",
                "blocklist": "false",
                "skipRedownload": "true",
            },
            destructive=True,
        )

    def calendar(self, start, end):
        """What's due between two times, monitored titles only."""
        return self.request(
            "GET",
            "/api/v3/calendar",
            params={
                "start": start.isoformat(),
                "end": end.isoformat(),
                "unmonitored": "false",
                "includeSeries": "true",
            },
            read_timeout=10,
            attempts=1,
        )

    def remove_failed_download(self, queue_id):
        """Remove and blocklist one download without Sonarr auto-redownloading."""
        return self.request(
            "DELETE",
            f"/api/v3/queue/{queue_id}",
            params={
                "removeFromClient": "true",
                "blocklist": "true",
                "skipRedownload": "true",
            },
            destructive=True,
        )

    def commands(self):
        return self.request("GET", "/api/v3/command")

    def diskspace(self):
        return self.request("GET", "/api/v3/diskspace")

    def monitor_episode(self, episode_id):
        """Monitor one episode; returns True only if it was unmonitored before."""
        episode = self.request("GET", f"/api/v3/episode/{episode_id}")
        if episode["monitored"]:
            return False
        episode["monitored"] = True
        self.request("PUT", f"/api/v3/episode/{episode_id}", json=episode)
        return True

    def monitor_season(self, series_id, season_number):
        """Monitor a whole season; returns True only if it was unmonitored before.

        Sonarr monitors an episode it learns about later (a newly announced one)
        only when its season is monitored, so monitoring the episodes alone misses
        them. Sonarr also monitors the season's existing episodes when the season
        flag changes.
        """
        series = self.request("GET", f"/api/v3/series/{series_id}")
        for season in series.get("seasons", []):
            if season.get("seasonNumber") == season_number:
                if season.get("monitored"):
                    return False
                season["monitored"] = True
                self.request("PUT", f"/api/v3/series/{series_id}", json=series)
                return True
        return False

    def set_episodes_monitored(self, episode_ids, monitored):
        """Bulk monitor or unmonitor episodes in one request."""
        if not episode_ids:
            return None
        return self.request(
            "PUT",
            "/api/v3/episode/monitor",
            json={"episodeIds": sorted(episode_ids), "monitored": monitored},
        )

    def releases(self, episode_id, wait=300):
        """Every release the indexers have for an episode, with Sonarr's verdict
        on each (this asks every indexer, so it can take a minute or two)."""
        return self.request(
            "GET",
            "/api/v3/release",
            params={"episodeId": episode_id},
            read_timeout=wait,
            attempts=1,
        )

    def season_releases(self, series_id, season_number, wait=300):
        """The same for a season: whole seasons and single episodes alike."""
        return self.request(
            "GET",
            "/api/v3/release",
            params={"seriesId": series_id, "seasonNumber": season_number},
            read_timeout=wait,
            attempts=1,
        )

    def ignore_replaced(self, series_id, title, media_title):
        """Never grab this release again for the show, from any indexer."""
        ignore_replaced(
            self, f"/api/v3/series/{series_id}", series_id, title, media_title
        )

    def ignore_for_series(self, series_id, label, pattern, name):
        """Make Sonarr ignore releases matching `pattern` for this series only."""
        _ignore_releases(self, f"/api/v3/series/{series_id}", label, pattern, name)

    def series_monitored(self, series_id):
        series = self.request("GET", f"/api/v3/series/{series_id}")
        return bool(series.get("monitored"))

    def monitor_series(self, series_id):
        """Monitor the series itself (not its seasons); True if it was unmonitored.

        Sonarr does not search for an unmonitored series even when its episodes
        are monitored, so a request for a show Sonarr has unmonitored (for example
        by a nightly "unmonitor ended shows" job) needs this first.
        """
        series = self.request("GET", f"/api/v3/series/{series_id}")
        if series.get("monitored"):
            return False
        series["monitored"] = True
        self.request("PUT", f"/api/v3/series/{series_id}", json=series)
        return True

    def unmonitor_seasons(self, series_id):
        """Unmonitor every season of a series; returns the season numbers changed.

        With a season unmonitored, Sonarr adds episodes it learns about later as
        unmonitored too, so nothing new downloads until Curatarr requests it.
        Sonarr also unmonitors each season's episodes when the flag changes.
        """
        series = self.request("GET", f"/api/v3/series/{series_id}")
        changed = [
            season["seasonNumber"]
            for season in series.get("seasons", [])
            if season.get("monitored")
        ]
        if changed:
            for season in series["seasons"]:
                season["monitored"] = False
            self.request("PUT", f"/api/v3/series/{series_id}", json=series)
        return changed

    def season_search(self, series_id, season_number):
        return self.request(
            "POST",
            "/api/v3/command",
            json={
                "name": "SeasonSearch",
                "seriesId": series_id,
                "seasonNumber": season_number,
            },
        )

    def unmonitor_episode(self, episode_id):
        """Unmonitor one episode; returns True only if it was monitored before."""
        episode = self.request("GET", f"/api/v3/episode/{episode_id}")
        if not episode["monitored"]:
            return False
        episode["monitored"] = False
        self.request("PUT", f"/api/v3/episode/{episode_id}", json=episode)
        return True

    def episode_grabs(self, episode_id):
        """The episode's download history, newest first, grabs only."""
        page = self.request(
            "GET",
            "/api/v3/history",
            params={
                "episodeId": episode_id,
                "eventType": 1,
                "sortKey": "date",
                "sortDirection": "descending",
                "pageSize": 20,
            },
        )
        rows = page.get("records", []) if isinstance(page, dict) else page or []
        return sorted(rows, key=lambda r: r.get("date") or "", reverse=True)

    def mark_failed(self, history_id):
        """Blocklist the release behind a grab, so it isn't downloaded again."""
        return self.request(
            "POST", f"/api/v3/history/failed/{history_id}", destructive=True
        )

    def episode_search(self, episode_ids):
        return self.request(
            "POST",
            "/api/v3/command",
            json={"name": "EpisodeSearch", "episodeIds": list(episode_ids)},
        )

    def delete_episode_file(self, file_id):
        return _gone_is_fine(
            lambda: self.request(
                "DELETE",
                f"/api/v3/episodefile/{file_id}",
                destructive=True,
                read_timeout=300,  # deleting from a network share can be slow
            )
        )

    def imports_since(self, since):
        """Files imported from downloads since ``since`` (an ISO time), with
        the download's name (data.droppedPath) and the episode they went to."""
        return self.request(
            "GET",
            "/api/v3/history/since",
            params={"date": since, "eventType": 3, "includeEpisode": "true"},
        )

    def episode(self, episode_id):
        return self.request("GET", f"/api/v3/episode/{episode_id}")

    def episode_file(self, file_id):
        return self.request("GET", f"/api/v3/episodefile/{file_id}")

    def rename_candidates(self, series_id):
        return self.request("GET", "/api/v3/rename", params={"seriesId": series_id})


class RadarrClient(ArrClient):
    status_path = "/api/v3/system/status"

    def releases(self, movie_id, wait=300):
        """Every release the indexers have for a film, with Radarr's verdict on
        each (this asks every indexer, so it can take a minute or two)."""
        return self.request(
            "GET",
            "/api/v3/release",
            params={"movieId": movie_id},
            read_timeout=wait,
            attempts=1,
        )

    def ignore_replaced(self, movie_id, title, media_title):
        """Never grab this release again for the film, from any indexer."""
        ignore_replaced(self, f"/api/v3/movie/{movie_id}", movie_id, title, media_title)

    def ignore_for_movie(self, movie_id, label, pattern, name):
        """Make Radarr ignore releases matching `pattern` for this film only."""
        _ignore_releases(self, f"/api/v3/movie/{movie_id}", label, pattern, name)

    def movies(self):
        return self.request("GET", "/api/v3/movie")

    def lookup(self, text):
        """Titles matching a name (or "tvdb:123"), those it has included."""
        return self.request(
            "GET", "/api/v3/movie/lookup", params={"term": text}, attempts=1
        )

    def quality_profiles(self):
        return self.request("GET", "/api/v3/qualityprofile")

    def root_folders(self):
        return self.request("GET", "/api/v3/rootfolder")

    def movie(self, movie_id):
        return self.request("GET", f"/api/v3/movie/{movie_id}")

    def queue(self):
        return self.request("GET", "/api/v3/queue/details")

    def queue_records(self, quick=False):
        """Current downloads, including import warnings and movie details.
        ``quick``: one short try, for a page that's waiting on the answer."""
        page = self.request(
            "GET",
            "/api/v3/queue",
            read_timeout=5 if quick else None,
            attempts=1 if quick else None,
            params={
                "page": 1,
                "pageSize": 1000,
                "includeUnknownMovieItems": "true",
                "includeMovie": "true",
            },
        )
        if page.get("totalRecords", 0) > len(page.get("records", [])):
            raise IntegrationError("Radarr queue is too large to review safely")
        return page.get("records", [])

    def cancel_download(self, queue_id):
        """Stop a download and delete its files; the release isn't refused."""
        return self.request(
            "DELETE",
            f"/api/v3/queue/{queue_id}",
            params={
                "removeFromClient": "true",
                "blocklist": "false",
                "skipRedownload": "true",
            },
            destructive=True,
        )

    def calendar(self, start, end):
        """What's due between two times, monitored titles only."""
        return self.request(
            "GET",
            "/api/v3/calendar",
            params={
                "start": start.isoformat(),
                "end": end.isoformat(),
                "unmonitored": "false",
                "includeSeries": "true",
            },
            read_timeout=10,
            attempts=1,
        )

    def remove_failed_download(self, queue_id):
        """Remove and blocklist one download without Radarr auto-redownloading."""
        return self.request(
            "DELETE",
            f"/api/v3/queue/{queue_id}",
            params={
                "removeFromClient": "true",
                "blocklist": "true",
                "skipRedownload": "true",
            },
            destructive=True,
        )

    def commands(self):
        return self.request("GET", "/api/v3/command")

    def diskspace(self):
        return self.request("GET", "/api/v3/diskspace")

    def grabs(self, movie_id):
        """The movie's download history, newest first, grabs only."""
        rows = self.request(
            "GET",
            "/api/v3/history/movie",
            params={"movieId": movie_id, "eventType": 1},
        )
        return sorted(rows or [], key=lambda r: r.get("date") or "", reverse=True)

    def current_grab(self, movie):
        """The grab the movie's file came from, or None: the newest grab only
        when its name matches the file's (a file imported by hand has no grab
        of its own, and the newest one is some earlier copy)."""
        current = (movie or {}).get("movieFile") or {}
        names = {
            str(current.get(key) or "").rsplit("/", 1)[-1].lower()
            for key in ("sceneName", "relativePath", "originalFilePath")
        } - {""}
        names |= {n.rsplit(".", 1)[0] for n in names}
        grabs = self.grabs(movie["id"]) if movie and movie.get("id") else []
        if not grabs:
            return None
        title = str(grabs[0].get("sourceTitle") or "").lower()
        return grabs[0] if title and title in names else None

    def mark_failed(self, history_id):
        """Blocklist the release behind a grab, so it isn't downloaded again."""
        return self.request(
            "POST", f"/api/v3/history/failed/{history_id}", destructive=True
        )

    def delete_movie_file(self, file_id):
        return _gone_is_fine(
            lambda: self.request(
                "DELETE",
                f"/api/v3/moviefile/{file_id}",
                destructive=True,
                read_timeout=300,  # deleting from a network share can be slow
            )
        )

    def search_movie(self, movie_id):
        return self.request(
            "POST",
            "/api/v3/command",
            json={"name": "MoviesSearch", "movieIds": [movie_id]},
        )

    def rescan_movie(self, movie_id):
        return self.request(
            "POST", "/api/v3/command", json={"name": "RescanMovie", "movieId": movie_id}
        )

    def collections(self):
        return self.request("GET", "/api/v3/collection")

    def collection(self, collection_id):
        return self.request("GET", f"/api/v3/collection/{collection_id}")

    def update_collection(self, collection):
        return self.request(
            "PUT", f"/api/v3/collection/{collection['id']}", json=collection
        )

    def recommendations(self):
        """Films TMDB recommends from the ones in the library."""
        return self.request(
            "GET",
            "/api/v3/importlist/movie",
            params={
                "includeRecommendations": "true",
                "includeTrending": "false",
                "includePopular": "false",
            },
        )

    def lookup_tmdb(self, tmdb_id):
        return self.request(
            "GET", "/api/v3/movie/lookup/tmdb", params={"tmdbId": tmdb_id}
        )

    def add_movie(self, movie):
        return self.request("POST", "/api/v3/movie", json=movie)

    def delete_movie(self, movie_id, *, exclude=False):
        """Delete a film and its files; ``exclude`` keeps Radarr's import
        lists from adding it straight back."""
        return self.request(
            "DELETE",
            f"/api/v3/movie/{movie_id}",
            params={
                "deleteFiles": "true",
                "addImportExclusion": "true" if exclude else "false",
            },
            destructive=True,
        )

    def list_movies(self):
        """Films currently on Radarr's import lists (TMDB ids, cached by Radarr)."""
        return self.request(
            "GET",
            "/api/v3/importlist/movie",
            params={
                "includeRecommendations": "false",
                "includeTrending": "false",
                "includePopular": "false",
            },
        )

    def save_import_list(self, entry):
        """forceSave: without it the list is fetched as a test first, and a
        site that's down would stop someone turning its list off."""
        return self.request(
            "PUT",
            f"/api/v3/importlist/{entry['id']}",
            params={"forceSave": "true"},
            json=entry,
        )

    def import_lists(self):
        return self.request("GET", "/api/v3/importlist")

    def quality_profile(self, profile_id):
        return self.request("GET", f"/api/v3/qualityprofile/{profile_id}")

    def custom_formats(self):
        return self.request("GET", "/api/v3/customformat")

    def add_exclusion(self, tmdb_id, title, year):
        """Keep Radarr's import lists from adding this film again."""
        return self.request(
            "POST",
            "/api/v3/exclusions",
            json={"tmdbId": int(tmdb_id), "movieTitle": title, "movieYear": year or 0},
        )

    def set_monitored(self, movie_id, monitored):
        return self.set_films_monitored([movie_id], monitored)

    def set_films_monitored(self, movie_ids, monitored):
        return self.request(
            "PUT",
            "/api/v3/movie/editor",
            json={"movieIds": sorted(movie_ids), "monitored": monitored},
        )


class SeerrClient(Client):
    """Seerr (or Jellyseerr/Overseerr): who asked for what. Read-only."""

    status_path = "/api/v1/status"

    def requests(self, limit=2000):
        """Every request, newest first, in pages of 100."""
        rows, skip = [], 0
        while skip < limit:
            page = self.request(
                "GET",
                "/api/v1/request",
                params={"take": 100, "skip": skip, "sort": "added", "filter": "all"},
            )
            results = (page or {}).get("results") or []
            rows += results
            if len(results) < 100:
                break
            skip += 100
        return rows


CLIENTS = {
    "jellyfin": JellyfinClient,
    "sonarr": SonarrClient,
    "radarr": RadarrClient,
    "seerr": SeerrClient,
}

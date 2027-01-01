"""A title's other pictures: its wide tile, background, logo and banner, put
on and restored like posters, imported, asked for in prompts, and shown to
one account by the Jellyfin plugin."""

import os
import time
from io import BytesIO

from PIL import Image
from test_custom_posters import _favourite, _picture
from test_enrichment import _movie, media_env  # noqa: F401

from curatarr import custom_posters, db
from curatarr.integrations import IntegrationError


def _logo(size=(600, 200)):
    output = BytesIO()
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    image.paste((240, 200, 40, 255), (50, 50, 550, 150))
    image.save(output, format="PNG")
    return output.getvalue()


class KindsJellyfin:
    """A Jellyfin with a picture per type; a title without one answers 404."""

    def __init__(self, **pictures):
        self.pictures = dict(pictures)
        self.uploads, self.deleted, self.downloaded = [], [], []

    def image(self, _item_id, kind="Primary"):
        if kind not in self.pictures:
            raise IntegrationError("Jellyfin GET image failed", 404)
        return self.pictures[kind]

    def put_image(self, _item_id, data, kind="Primary", mimetype="image/jpeg"):
        self.pictures[kind] = data
        self.uploads.append((kind, mimetype))

    def delete_image(self, _item_id, kind, index):
        self.pictures.pop(kind, None)
        self.deleted.append((kind, index))

    def image_list(self, _item_id):
        return []

    def remote_images(self, _item_id, _kind="Primary"):
        return []

    def download_remote_image(self, _item_id, image, _kind="Primary"):
        self.downloaded.append(image["Url"])

    def users(self):
        return [{"Id": u, "PrimaryImageTag": None} for u in ("u1", "u2")]

    def item_details(self, ids):
        return [{"Id": i, "ImageTags": {"Primary": "tag-1"}} for i in ids]


def _fake(monkeypatch, **pictures):
    jellyfin = KindsJellyfin(**pictures)
    monkeypatch.setattr("curatarr.services.client", lambda _kind: jellyfin)
    return jellyfin


def test_a_background_goes_on_and_the_original_comes_back(app, monkeypatch):
    _library, media, _part = _movie()
    original = _picture("#334455", size=(1920, 1080))
    jellyfin = _fake(monkeypatch, Primary=_picture("#223344"), Backdrop=original)
    record = custom_posters.apply(
        media, _picture("#aa3322", size=(1920, 1080)), "Uploaded", kind="Backdrop"
    )
    assert record.image_type == "Backdrop" and record.original_path
    assert jellyfin.uploads == [("Backdrop", "image/jpeg")]
    assert custom_posters.active(media.id) is None  # the poster is untouched
    assert custom_posters.active(media.id, kind="Backdrop") == record
    said = custom_posters.restore(record)
    assert "original background" in said
    assert custom_posters._same_picture(jellyfin.pictures["Backdrop"], original)


def test_a_logo_stays_see_through_and_one_it_never_had_is_removed(app, monkeypatch):
    _library, media, _part = _movie()
    jellyfin = _fake(monkeypatch, Primary=_picture("#223344"))  # no logo
    record = custom_posters.apply(media, _logo(), "Uploaded", kind="Logo")
    assert record.original_path == "" and record.image_path.endswith(".png")
    assert jellyfin.uploads == [("Logo", "image/png")]
    kept = Image.open(BytesIO(jellyfin.pictures["Logo"]))
    assert kept.mode == "RGBA" and kept.getpixel((5, 5))[3] == 0
    said = custom_posters.restore(record)
    assert "no logo again" in said and jellyfin.deleted == [("Logo", 0)]


def test_a_word_in_the_file_name_says_which_picture(app, monkeypatch, tmp_path):
    assert custom_posters.split_kind("08_the-big-lebowski-1998.thumb.jpg") == (
        "Thumb",
        "08_the-big-lebowski-1998.jpg",
    )
    assert custom_posters.split_kind("Film (1998).logo.png") == (
        "Logo",
        "Film (1998).png",
    )
    assert custom_posters.split_kind("Mr. Robot.jpg") == ("Primary", "Mr. Robot.jpg")
    assert custom_posters.split_kind("08_film.jpg") == ("Primary", "08_film.jpg")
    _library, media, _part = _movie()
    jellyfin = _fake(monkeypatch, Primary=_picture("#223344"))
    custom_posters.save_settings(str(tmp_path))
    settled = time.time() - 60
    files = {
        "01_film.backdrop.jpg": _picture("#aa3322", size=(1920, 1080)),
        "01_film.logo.png": _logo(),
        "01_film.banner.jpg": _picture("#3322aa", size=(1000, 185)),
    }
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
        os.utime(tmp_path / name, (settled, settled))
    assert custom_posters.sweep() == 3
    assert {kind for kind, _mime in jellyfin.uploads} == {"Backdrop", "Logo", "Banner"}
    assert custom_posters.active(media.id) is None
    assert custom_posters.active(media.id, kind="Logo").source == "01_film.logo.png"


def test_prompts_ask_for_a_matching_set(app, monkeypatch):
    from curatarr.models import UserMediaState

    _library, media, _part = _movie("/movies/The Big Lebowski (1998)/Film.mkv")
    media.title = "The Big Lebowski"
    db.session.add(
        UserMediaState(media_identity_id=media.id, jellyfin_user_id="u1", favorite=True)
    )
    db.session.commit()
    _fake(monkeypatch, Primary=_picture("#223344"))
    kinds = ["Primary", "Thumb", "Backdrop", "Logo"]
    titles = custom_posters.prompt_titles("favourites", True, kinds)
    described = custom_posters.describe(titles, kinds)
    files = described[0]["files"]
    assert files["Thumb"] == "01_the-big-lebowski-1998.thumb.jpg"
    assert files["Logo"] == "01_the-big-lebowski-1998.logo.png"
    text = custom_posters.prompts(
        described, batch=10, photos="", people="", output="/posters"
    )[0]
    assert "matching set" in text and "transparent background" in text
    assert "own logo lettering" in text and "Never a plain or generic font" in text
    assert "not typed on afterwards with code" in text
    assert "Wide tile → 01_the-big-lebowski-1998.thumb.jpg" in text
    assert "Banner:" not in text  # not asked for
    # Each file name finds its title and type.
    for kind, name in files.items():
        found, plain = custom_posters.split_kind(name)
        assert found == kind
        assert custom_posters.match(plain, custom_posters._titles())[0] == media
    # Skipped only once it has every picture asked for.
    custom_posters.apply(media, _picture("#cc2222"), "Uploaded")
    assert custom_posters.prompt_titles("favourites", True, kinds) == [media]
    assert custom_posters.prompt_titles("favourites", True, ["Primary"]) == []


def test_prompts_ask_only_for_whats_missing(app, monkeypatch, tmp_path):
    from curatarr.models import UserMediaState

    _library, media, part = _movie("/movies/The Big Lebowski (1998)/Film.mkv")
    media.title = "The Big Lebowski"
    db.session.add(
        UserMediaState(media_identity_id=media.id, jellyfin_user_id="u1", favorite=True)
    )
    db.session.commit()
    _fake(monkeypatch, Primary=_picture("#223344"))
    custom_posters.save_settings(str(tmp_path))
    (tmp_path / "07_the-big-lebowski.jpg").write_bytes(_picture("#cc2222"))
    custom_posters.apply(media, _picture("#cc2222"), "07_the-big-lebowski.jpg")
    kinds = ["Primary", "Thumb", "Logo"]
    titles = custom_posters.prompt_titles("favourites", True, kinds)
    entry = custom_posters.describe(titles, kinds, skip_done=True)[0]
    # The poster's done: not asked for again; the others go beside it.
    assert entry["files"] == {
        "Thumb": "07_the-big-lebowski.thumb.jpg",
        "Logo": "07_the-big-lebowski.logo.png",
    }
    assert entry["made"] == "07_the-big-lebowski.jpg"
    text = custom_posters.prompts(
        [entry], batch=5, photos="", people="", output=str(tmp_path)
    )[0]
    assert "Its poster is already made" in text and "Poster →" not in text
    assert "Poster:" not in text  # its description isn't asked for either
    # Without skipping, the whole set is asked for again.
    again = custom_posters.describe(titles, kinds)[0]
    assert set(again["files"]) == set(kinds) and again["made"] is None
    # A deleted title needs no pictures.
    part.has_file = False
    db.session.commit()
    assert custom_posters.prompt_titles("favourites", False, kinds) == []


def test_the_plugin_lists_each_accounts_pictures_by_type(app, client, monkeypatch):
    from curatarr.services import set_setting

    _library, media, _part = _movie()
    _fake(monkeypatch, Primary=_picture("#223344", size=(400, 600)))
    set_setting("jellyfin_user_names", {"u1": "Sam", "u2": "Alex"})
    set_setting("webhook_token", "secret")
    db.session.commit()
    custom_posters.apply(media, _picture("#cc2222"), "01_film.jpg", user_id="u1")
    custom_posters.apply(
        media,
        _picture("#22aa22", size=(1920, 1080)),
        "01_film.backdrop.jpg",
        user_id="u1",
        kind="Backdrop",
    )
    custom_posters.apply(media, _logo(), "01_film.logo.png", user_id="u2", kind="Logo")
    gallery = client.get("/library/posters").text
    assert "Background · Sam" in gallery and "Logo · Alex" in gallery
    assert gallery.count("data-full=") == 3 and "lightbox.js" in gallery
    page = client.get(f"/titles/{media.id}").text
    assert "Show the background full screen" in page and "its logo" in page
    assert page.count('class="picture-set"') == 2  # each has their own
    # Version 1 (plugins before 0.8.0.0): posters only.
    old = custom_posters.plugin_list()
    assert [(e["user"], e["wide"]) for e in old] == [("u1", True)]
    listing = client.get(
        "/api/v1/jellyfin/posters?v=2", headers={"X-Curatarr-Token": "secret"}
    ).get_json()
    assert listing["version"] == 2
    kinds = {(e["user"], e["kind"]): e for e in listing["posters"]}
    # Sam: the poster (with a wide tile made from it, its "wide" version, under
    # its tag as plugin 0.7.0.0 had it, so those files are kept) and the
    # background; Alex: only the logo (no poster of their own to make others from).
    assert set(kinds) == {("u1", "Primary"), ("u1", "Backdrop"), ("u2", "Logo")}
    assert kinds["u1", "Primary"]["wide"]
    assert kinds["u1", "Primary"]["tag"] == old[0]["tag"]
    wide = Image.open(
        BytesIO(custom_posters.plugin_picture(kinds["u1", "Primary"]["id"], wide=True))
    )
    assert wide.size == (1280, 720)
    background = custom_posters.plugin_picture(kinds["u1", "Backdrop"]["id"])
    assert Image.open(BytesIO(background)).getpixel((960, 540))[1] > 150  # its own
    logo = client.get(
        f"/api/v1/jellyfin/posters/{kinds['u2', 'Logo']['id']}.jpg",
        headers={"X-Curatarr-Token": "secret"},
    )
    assert logo.mimetype == "image/png"
    # Made-up backgrounds and banners when chosen; Jellyfin's own wide tile.
    client.post(
        "/library/posters/fallbacks",
        data={"Thumb": "own", "Backdrop": "blurred", "Banner": "widened"},
    )
    assert custom_posters.fallbacks() == {
        "Thumb": "own",
        "Backdrop": "blurred",
        "Banner": "widened",
    }
    kinds = {(e["user"], e["kind"]): e for e in custom_posters.plugin_list(2)}
    assert ("u1", "Thumb") not in kinds and not kinds["u1", "Primary"]["wide"]
    banner = Image.open(
        BytesIO(custom_posters.plugin_picture(kinds["u1", "Banner"]["id"]))
    )
    assert banner.size == (1000, 185)
    assert [e["wide"] for e in custom_posters.plugin_list()] == [False]


def test_an_accounts_wide_tile_counts_down_and_carries_the_ribbon(app, monkeypatch):
    from curatarr.models import PosterSnapshot, PurgeCandidate
    from curatarr.services import set_setting

    _library, media, _part = _movie()
    _fake(monkeypatch, Primary=_picture("#223344", size=(400, 600)))
    set_setting("jellyfin_user_names", {"u1": "Sam", "u2": "Alex"})
    db.session.commit()
    thumb = _picture("#2244aa", size=(1280, 720))
    custom_posters.apply(media, thumb, "Uploaded", user_id="u2", kind="Thumb")
    _favourite(media, "u1")
    custom_posters.save_ribbon_settings(
        {"enabled": "on", "see-u2-u1": "on"}, [("u1", "Sam"), ("u2", "Alex")]
    )
    entry = next(e for e in custom_posters.plugin_list(2) if e["kind"] == "Thumb")
    poster = next(e for e in custom_posters.plugin_list(2) if e["kind"] == "Primary")
    assert not poster["wide"]  # its own wide tile, not one made from the poster
    plain = custom_posters.plugin_picture(entry["id"])
    candidate = PurgeCandidate(
        media_identity_id=media.id,
        state="LEAVING_SOON",
        reason_code="unwatched",
        reason_text="test",
        reclaimable_bytes=0,
        score=0,
    )
    db.session.add(candidate)
    db.session.flush()
    db.session.add(
        PosterSnapshot(
            media_identity_id=media.id,
            jellyfin_item_id=media.jellyfin_id,
            candidate_id=candidate.id,
            image_type="Primary",
            active=True,
        )
    )
    db.session.commit()
    leaving = next(e for e in custom_posters.plugin_list(2) if e["kind"] == "Thumb")
    assert leaving["tag"] != entry["tag"]  # apps fetch it again
    counted = Image.open(BytesIO(custom_posters.plugin_picture(leaving["id"])))
    ribboned = Image.open(BytesIO(plain))
    # The countdown runs along the bottom; the ribbon moves to the top.
    bottom = (counted.width // 2, counted.height - 5)
    green = lambda image, at: image.getpixel(at)[1]
    assert green(counted, bottom) < 80  # red
    assert green(ribboned, bottom) > 150  # gold
    assert green(counted, (counted.width // 2, 5)) > 150  # gold, up top


def test_a_deleted_titles_pictures_are_retired(app, monkeypatch):
    from pathlib import Path

    from curatarr.models import LifecycleAction, PurgeCandidate

    _library, media, part = _movie()
    _fake(monkeypatch, Primary=_picture("#223344"))
    poster = custom_posters.apply(media, _picture("#cc2222"), "Up", user_id="u1")
    logo = custom_posters.apply(media, _logo(), "Up", user_id="u1", kind="Logo")
    candidate = PurgeCandidate(
        media_identity_id=media.id,
        state="COMPLETED",
        reason_code="unwatched",
        reason_text="test",
        reclaimable_bytes=0,
        score=0,
    )
    db.session.add(candidate)
    db.session.commit()
    assert custom_posters.retire_gone() == 0  # a dry run: its file's still there
    part.has_file = False
    db.session.commit()
    assert custom_posters.plugin_list(2)
    assert custom_posters.retire_gone() == 1
    assert custom_posters.plugin_list(2) == []
    assert not Path(poster.image_path).exists() and not Path(logo.image_path).exists()
    said = db.session.query(LifecycleAction).filter_by(
        action_type="custom_pictures_retired"
    )
    assert "2 custom pictures were removed" in said.one().reason_text
    assert custom_posters.retire_gone() == 0


def test_prompts_keep_the_reference_people_recognisable(app, client, tmp_path):
    entry = {
        "number": 1,
        "title": "Film",
        "year": 2016,
        "kind": "film",
        "genres": [],
        "overview": "",
        "file": "01_film.jpg",
        "files": {"Primary": "01_film.jpg", "Backdrop": "01_film.backdrop.jpg"},
        "made": None,
    }
    text = custom_posters.prompts(
        [entry], batch=5, photos="/photos", people="Sam and Alex", output="/out"
    )[0]
    assert "Reference photos of Sam and Alex" in text and "/photos" in text
    assert "in place of the actors" in text
    assert "from image inputs" in text and "side by side" in text
    assert "Make only the files listed" in text
    assert "Use all of their photos" in text and "plus the title's poster" in text
    assert "head-and-shoulders" not in text  # nothing made that Jellyfin doesn't use
    assert "a different photo leads each time" in text
    assert "In about half the titles' backgrounds" in text  # sometimes the cast
    assert "on the right-hand side, faces large" in text
    # A photos folder that isn't there is saved, with a warning.
    response = client.post(
        "/library/posters/prompts",
        data={"titles": "favourites", "batch": "5", "photos": "/no/such/folder"},
        follow_redirects=True,
    )
    assert "find the reference photos folder" in response.text
    assert custom_posters.prompt_options()["photos"] == "/no/such/folder"
    client.post(
        "/library/posters/prompts",
        data={"titles": "favourites", "batch": "5", "photos": str(tmp_path)},
    )
    assert custom_posters.prompt_options()["photos"] == str(tmp_path)


def test_prompts_ask_for_a_heightened_take_unless_told_otherwise(app, client, tmp_path):
    entry = {
        "number": 1,
        "title": "Film",
        "year": 2016,
        "kind": "film",
        "genres": [],
        "overview": "",
        "file": "01_film.jpg",
        "files": {"Primary": "01_film.jpg"},
        "made": None,
    }
    options = custom_posters.prompt_options()
    assert "heightened take on the story" in options["style"]  # the default
    text = custom_posters.prompts(
        [entry], batch=5, photos="", people="", output="/out", style=options["style"]
    )[0]
    assert "The look: An extreme, heightened take" in text and "sexual tension" in text
    assert "The look" in client.get("/library/posters").text
    client.post(
        "/library/posters/prompts",
        data={"titles": "favourites", "batch": "5", "style": "Quiet,  painterly."},
    )
    assert custom_posters.prompt_options()["style"] == "Quiet, painterly."
    client.post("/library/posters/prompts", data={"titles": "favourites", "batch": "5"})
    assert custom_posters.prompt_options()["style"] == ""  # emptied: none
    plain = custom_posters.prompts(
        [entry], batch=5, photos="", people="", output="/out", style=""
    )[0]
    assert "The look" not in plain


def test_prompts_point_to_the_original_art_as_a_tonal_reference(
    app, monkeypatch, tmp_path
):
    """Made from the story alone, the pictures lost the film's feel: each title
    lists its original art beside the file, for the AI to carry over."""
    from curatarr.models import UserMediaState

    folder = tmp_path / "Blazing Saddles (1974)"
    folder.mkdir()
    for name in ("folder.jpg", "backdrop.jpg", "logo.png"):
        (folder / name).write_bytes(b"x")
    _library, media, _part = _movie(str(folder / "Film.mkv"))
    media.title = "Blazing Saddles"
    db.session.add(
        UserMediaState(media_identity_id=media.id, jellyfin_user_id="u1", favorite=True)
    )
    db.session.commit()
    _fake(monkeypatch, Primary=_picture("#223344"))
    kinds = ["Primary", "Backdrop"]
    titles = custom_posters.prompt_titles("favourites", False, kinds)
    described = custom_posters.describe(titles, kinds)
    assert described[0]["originals"] == {
        "Primary": str(folder / "folder.jpg"),
        "Backdrop": str(folder / "backdrop.jpg"),
        "Logo": str(folder / "logo.png"),
    }
    text = custom_posters.prompts(
        described, batch=10, photos="", people="", output="/p"
    )[0]
    assert "tonal reference" in text and "colour palette, era" in text
    assert (
        f"Original art: poster {folder}/folder.jpg, background {folder}/backdrop.jpg"
        in text
    )
    # Off: no references.
    plain = custom_posters.describe(titles, kinds, with_originals=False)
    text = custom_posters.prompts(plain, batch=10, photos="", people="", output="/p")[0]
    assert "Original art" not in text


def test_the_gallery_shows_each_titles_set_once(app, client, monkeypatch):
    _library, media, _part = _movie("/movies/The Big Lebowski (1998)/Film.mkv")
    media.title = "The Big Lebowski"
    db.session.commit()
    _fake(monkeypatch, Primary=_picture("#223344"))
    custom_posters.apply(media, _picture("#cc2222"), "Uploaded")
    custom_posters.apply(
        media, _picture("#22cc22", (1920, 1080)), "Uploaded", kind="Backdrop"
    )
    custom_posters.apply(media, _logo(), "Uploaded", kind="Logo")
    posters = client.get("/library/posters").text
    assert 'href="/library/posters/gallery"' in posters
    front = client.get("/library/posters/gallery").text  # the posters' wall
    assert "1 title with posters made for them" in front
    assert "showcase-card" not in front and 'class="picture-wall-open"' in front
    assert f'data-change="/titles/{media.id}#poster"' in front
    assert "Logos</a>" in front and "Wide tiles</a>" not in front  # none of those
    page = client.get("/library/posters/gallery?view=sets").text
    assert "1 title with pictures made for them" in page and "gallery-show.js" in page
    assert page.count('class="showcase-card gallery-item"') == 1
    assert 'class="showcase-poster"' in page and 'class="showcase-logo"' in page
    assert "The Big Lebowski, its background" in page and "data-slideshow" in page
    assert "data-gallery-find" not in page  # one title: nothing to find
    assert "Keyboard shortcuts" in page
    show = f"/library/posters/gallery/{media.id}"
    assert f'href="{show}"' in page  # a card opens the title's own page
    one = client.get(show).text
    assert "1 of 1" in one and "The Big Lebowski</h1>" in one
    # Its poster first, beside the original; its other types as tabs.
    own = f"/library/posters/original/{media.id}/Primary"
    assert 'class="gallery-strip gallery-strip-primary"' in one
    assert f'data-full="{own}"' in one and f'data-original="{own}"' in one
    assert "<kbd>1</kbd> Original" in one and "<kbd>2</kbd> Made for everyone" in one
    assert all(k in one for k in ("Poster</a>", "Background</a>", "Logo</a>"))
    backdrop = client.get(f"{show}?kind=Backdrop").text
    assert 'class="gallery-strip gallery-strip-backdrop"' in backdrop
    assert "The Big Lebowski, its background made for everyone" in backdrop
    assert client.get(f"{show}?kind=Banner").text.count("gallery-strip-primary") == 1
    assert client.get("/library/posters/gallery/not-a-title").status_code == 404
    backgrounds = client.get("/library/posters/gallery?view=backgrounds").text
    assert "1 title with backgrounds made for them" in backgrounds
    assert (
        "The Big Lebowski, its background" in backgrounds
        and "showcase-card" not in backgrounds
    )
    tiles = client.get("/library/posters/gallery?view=tiles").text
    assert "0 titles with wide tiles" in tiles  # it has none
    empty = custom_posters.showcase()
    assert set(empty[0]["pictures"]) == {"Primary", "Backdrop", "Logo"}


def test_the_gallery_puts_each_original_beside_what_was_made(app, client, monkeypatch):
    _library, media, _part = _movie("/movies/The Big Lebowski (1998)/Film.mkv")
    media.title, media.year = "The Big Lebowski", 1998
    db.session.commit()
    _fake(monkeypatch, Primary=_picture("#223344"))
    custom_posters.apply(media, _picture("#cc2222"), "Uploaded")
    page = client.get("/library/posters/gallery?view=compare").text
    assert "Before &amp; after" in page and 'class="compare-pair gallery-item"' in page
    assert "1 title with posters made for them" in page
    own = f"/library/posters/original/{media.id}/Primary"
    assert own in page and "its original poster" in page
    # The original is the picture it replaced, not the one made.
    shown = Image.open(BytesIO(client.get(own).data)).convert("RGB")
    assert shown.getpixel((5, 5))[2] > shown.getpixel((5, 5))[0]  # blue, not red
    # One type at a time: it has no background made.
    none = client.get("/library/posters/gallery?view=compare&kind=Backdrop").text
    assert "0 titles with backgrounds" in none
    odd = client.get("/library/posters/gallery?view=compare&kind=Nope").text
    assert "compare-sides-many" not in page
    assert "with posters made for them" in odd
    assert client.get(f"/library/posters/original/{media.id}/Nope").status_code == 404


def test_each_accounts_version_is_set_beside_the_original(app, client, monkeypatch):
    """Most custom pictures are one account's own: the Gallery showed only
    the first, so the versions couldn't be compared."""
    from curatarr.services import set_setting

    _library, media, _part = _movie("/movies/Heat (1995)/Film.mkv")
    media.title = "Heat"
    db.session.commit()
    set_setting("jellyfin_user_names", {"u1": "Sam", "u2": "Alex", "u3": "Pat"})
    _fake(monkeypatch, Primary=_picture("#223344"))
    custom_posters.apply(media, _picture("#cc2222"), "Uploaded", user_id="u1")
    custom_posters.apply(media, _picture("#22cc22"), "Uploaded", user_id="u2")
    same = custom_posters.apply(media, _picture("#22cc22"), "Uploaded", user_id="u3")
    found = custom_posters.versions(custom_posters.gallery_groups())
    assert sorted(v["who"] for v in found[media.id]["Primary"]) == ["Alex, Pat", "Sam"]
    one = client.get(f"/library/posters/gallery/{media.id}").text
    assert "Made for Sam" in one and "Made for Alex, Pat" in one
    assert (
        one.count(f'data-original="/library/posters/original/{media.id}/Primary"') == 2
    )
    wall = client.get("/library/posters/gallery?view=compare").text
    assert "compare-sides-many" in wall and "2 versions" in wall
    posters = client.get("/library/posters/gallery?view=posters").text
    assert "2 versions" in posters and "data-original=" in posters
    assert "up to 2 versions" in client.get("/library/posters/gallery?view=sets").text
    # Full screen steps through every version, not just the one on the wall.
    assert posters.count('data-who="Made for') == 2
    assert "Heat, its poster made for Alex, Pat" in posters
    sam = client.get("/library/posters/gallery?as=u1").text
    assert "Made for Sam" in sam and "Alex, Pat" not in sam
    everyone = custom_posters.apply(media, _picture("#2222cc", (640, 960)), "Uploaded")
    sees = client.get("/library/posters/gallery?as=u1").text
    assert "Made for Sam" in sees and "Made for everyone" not in sees
    custom_posters.restore(everyone)
    assert "Made for" in client.get("/library/posters/gallery?as=nobody").text
    assert same.jellyfin_user_id == "u3"


def test_the_worker_makes_the_gallerys_copies_ahead(app, client, monkeypatch, tmp_path):
    """Flipping through the Gallery waited on each picture's smaller copy (and
    its original from Jellyfin) being made as it was first shown."""
    from curatarr import artwork_jobs, sized

    _library, media, _part = _movie("/movies/Heat (1995)/Film.mkv")
    db.session.commit()
    _fake(monkeypatch, Primary=_picture("#223344"))
    poster = custom_posters.apply(media, _picture("#cc2222"), "Uploaded", user_id="u1")
    original = tmp_path / "original.jpg"
    original.write_bytes(_picture("#2222cc"))
    monkeypatch.setattr(artwork_jobs, "original_art", lambda m, k: original)
    assert sized.warm() == 1
    made = {p.name.rsplit("-", 1)[0] for p in sized.folder().glob("*.webp")}
    assert made == {
        f"{key}-{w}" for key in (poster.id, f"o-{media.id}-Primary") for w in sized.WARM
    }
    stamps = {p: p.stat().st_mtime_ns for p in sized.folder().glob("*.webp")}
    sized.warm()  # all made already: none made again
    assert {p: p.stat().st_mtime_ns for p in sized.folder().glob("*.webp")} == stamps
    # Full screen asks for one of them, and gets it from what was made.
    shown = client.get(f"/library/posters/{poster.id}.jpg?w=1440")
    assert shown.status_code == 200 and shown.mimetype == "image/webp"


def test_an_unchanged_original_isnt_rewritten(app, monkeypatch, tmp_path):
    """Checked against Jellyfin's once a day; rewritten each time, its
    smaller copies were made again each day as well."""
    from curatarr import artwork_jobs

    _library, media, _part = _movie("/movies/Heat (1995)/Film.mkv")
    db.session.commit()
    monkeypatch.setattr(artwork_jobs, "staging", lambda: tmp_path / "staging")
    monkeypatch.setattr(custom_posters, "originals", lambda m: {})
    monkeypatch.setattr(custom_posters, "active", lambda *a, **k: None)
    sent = {"data": _picture("#2222cc")}
    monkeypatch.setattr(custom_posters, "_original", lambda m, j, k: sent["data"])
    monkeypatch.setattr("curatarr.services.client", lambda kind: object())
    first = artwork_jobs.original_art(media, "Primary")
    old = time.time() - 2 * artwork_jobs.ORIGINALS_FOR_A_DAY
    os.utime(first, (old, old))
    assert artwork_jobs.original_art(media, "Primary") == first
    assert first.stat().st_mtime == old  # the same picture: left as it was
    assert first.with_name(first.name + ".checked").exists()
    assert artwork_jobs.original_art(media, "Primary") == first  # checked: fresh
    sent["data"] = _picture("#22cc22")
    os.utime(first.with_name(first.name + ".checked"), (old, old))
    artwork_jobs.original_art(media, "Primary")
    assert first.stat().st_mtime > old  # a new picture: written


def test_a_title_without_that_picture_is_asked_once_a_day(app, monkeypatch, tmp_path):
    """Most titles have no banner: asked about on every pass, the worker
    made over half a million requests to Jellyfin a day."""
    from curatarr import artwork_jobs

    _library, media, _part = _movie("/movies/Heat (1995)/Film.mkv")
    db.session.commit()
    monkeypatch.setattr(artwork_jobs, "staging", lambda: tmp_path / "staging")
    monkeypatch.setattr(custom_posters, "originals", lambda m: {})
    monkeypatch.setattr(custom_posters, "active", lambda *a, **k: None)
    asked = []
    sent = {"data": None}

    def original(m, j, k):
        asked.append(k)
        return sent["data"]

    monkeypatch.setattr(custom_posters, "_original", original)
    monkeypatch.setattr("curatarr.services.client", lambda kind: object())
    assert artwork_jobs.original_art(media, "Banner") is None
    assert artwork_jobs.original_art(media, "Banner") is None
    assert asked == ["Banner"]
    checked = tmp_path / "artwork_originals" / f"{media.id}-Banner.jpg.checked"
    old = time.time() - 2 * artwork_jobs.ORIGINALS_FOR_A_DAY
    os.utime(checked, (old, old))
    sent["data"] = _picture("#2222cc")  # a banner since
    assert artwork_jobs.original_art(media, "Banner").is_file()
    assert asked == ["Banner", "Banner"]

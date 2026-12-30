<p align="center">
  <img src="curatarr/static/logo.svg" alt="" width="96">
</p>

<h1 align="center">Curatarr</h1>

<p align="center">
  <strong>The caretaker your Jellyfin library has been missing.</strong><br>
  It learns what your household actually watches, keeps the disk from filling up, fetches the next season before anyone asks, and fixes the downloads that came out wrong.
</p>

<p align="center">
  <a href="#get-started">Get started</a> ·
  <a href="#feature-list">Features</a> ·
  <a href="docs/INSTALL.md">Install</a> ·
  <a href="docs/FEATURES.md">How it works</a> ·
  <a href="docs/API.md">API</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="docs/DEVELOPMENT.md">Development</a>
</p>

---

## Get started

**Starting from nothing?** One install on a Windows or Linux computer gives you Jellyfin to watch with, everything that finds and downloads films and shows, and Curatarr to run it all from, already connected. Curatarr then walks you through the rest, one question at a time.

### ➡️ [Install everything in one go](docs/EVERYTHING.md)

**Already have Jellyfin, with Sonarr or Radarr?** [Add Curatarr to them](docs/INSTALL.md).

## What works with it

The one install brings Jellyfin, Sonarr and Radarr with it. Adding Curatarr to apps you already have, you need:

| | |
|---|---|
| **Jellyfin** | Required. Curatarr reads who watched what, and you sign in with your Jellyfin account. |
| **Sonarr** and/or **Radarr** | At least one. With Sonarr, Curatarr looks after your TV shows; with Radarr, your films; with both, everything. |

Add these when you want more:

| Optional | Unlocks |
|---|---|
| Jellyfin **Webhook** plugin | Instant reactions to playback (otherwise Curatarr catches up hourly) |
| The **Curatarr plugin for Jellyfin** ([jellyfin-plugin](jellyfin-plugin/README.md)) | Delete in any Jellyfin app goes through Radarr and Sonarr instead of deleting files behind their backs (a film is marked Leaving Soon first, a show is removed), each device plays the copy and audio track it can play without converting, and each account can have posters (and other pictures) of its own |
| **FFmpeg** and **MKVToolNix** | Chapters, English-dub checks, file problem checks |
| **Local AI**: Whisper (installed with the `chapters` extra) and **Ollama** with a model (e.g. `qwen3:14b`), ideally on an NVIDIA GPU | Smart Chapters, subtitles, recap and preview detection, Fun facts, search by what was said |
| Jellyfin **Intro Skipper** plugin | Not needed: Curatarr finds intros, credits, recaps and previews itself, and its own Jellyfin plugin shows the skip buttons ([how to switch them on](docs/FEATURES.md#recaps-previews-and-skip-markers)). If it's installed, Curatarr reads its finds too and corrects them, and keeps them when it's uninstalled |
| **Seerr** (or Jellyseerr/Overseerr) | Requested titles are kept until whoever asked has watched them |

Everything runs on your own server. No cloud service, no account, no tracking. Free and open source (MIT).

![Home: everything that needs you, in one list](docs/images/overview.png)

## Why you'll want it

### 💾 Never run out of space, and never lose what someone's in the middle of
When a disk runs low, Curatarr picks the titles nobody has touched for longest and puts them on a **Leaving Soon** shelf: a red countdown tag on the poster in Jellyfin ("14 DAYS LEFT"), and a Leaving Soon collection everyone can browse. Anyone who presses play saves it. New arrivals get a grace period, favourites go to the back of the line, and you can keep, snooze or protect anything for good.

It knows what your household cares about, too:

- **Asked for it in Seerr?** It stays until whoever asked has watched it.
- **The comfort rewatches** go to the back of the line without anyone pressing Keep.
- **What an import list dragged in** and nobody played goes first.
- **In someone's playlist?** Automatic cleanup leaves it alone (you can still remove it yourself).
- **Halloween films stay through October** (and Christmas ones through December), and can even come back before their season.
- **Shrink instead of delete:** swap a 25 GB copy of a film you keep for a 6 GB one, only if one exists.
- **A disk forecast** says when you'll run low at this week's pace, and what would go first.
- **Recently watched and added** on Home: what each person watched lately, and what just arrived.

#### How Leaving Soon works

1. **A title is picked**: the disk is running low and nobody has touched it for longest, or you chose **Remove** in Curatarr, or someone pressed **Delete** in a Jellyfin app (with the [Curatarr plugin for Jellyfin](jellyfin-plugin/README.md)).
2. **Everyone can see it's going.** For the notice period (14 days by default) its poster, home-screen card and backdrop in Jellyfin count down the days, and it joins a **Leaving Soon** collection.
3. **Anyone can save it** by pressing play. You can also **Keep** it, snooze it or protect it for good in Curatarr. The original pictures come back within seconds.
4. **Otherwise it goes** through Radarr or Sonarr when the notice ends, so nothing downloads it straight back. In dry run (where every library starts), Curatarr only records what it would have removed.

![Leaving Soon in Jellyfin: a red countdown tag on the poster, a ribbon on the home-screen card, and a smaller tag on the backdrop](docs/images/leaving-soon.png)

![The Leaving Soon collection in Jellyfin, with its own poster, beside posters counting down from 12 days left to the last day](docs/images/leaving-soon-collection.png)

![To do, making space: why each title was picked, and what happens next](docs/images/review.png)

### 📺 The next episode is already there
Finish an episode and Curatarr asks Sonarr for the rest of the season, and the next one, before anyone has to. The episodes people are about to watch get their chapters, subtitles and skip markers first, and a film stopped in its end credits counts as watched, so Continue Watching holds only what's really unfinished. Shows nobody continued stop downloading. Every show keeps its first few episodes, so there's always something to start on; if one of those never arrived, Curatarr says so and searches once at a click.

### 🛠️ Bad downloads, caught and fixed
Curatarr checks every file so you don't find out halfway through a film:

- **Subtitles burned into the picture** that can't be turned off
- **Incomplete downloads** where the picture stops before the end, and files much shorter than they should be
- **The wrong show entirely**: a 1987 namesake filed under your 2019 series
- **No English audio** on a film that was sold as an English dub
- **Wrong episodes**: a file whose dialogue matches a different episode's summary
- **Misfiled episodes**: an episode Sonarr filed in another's slot is moved back where it belongs
- **Downloads that never imported**: blocklist a stuck release, clear its download files and ask Sonarr or Radarr to try another

Each problem is listed with a button to fix it, and once you trust a kind of fix, Settings → Automatic lets Curatarr do it by itself whenever it can be sure. Every **Replace** first checks that a better copy actually exists; only then does it blocklist the bad release, delete the file and grab the new one. If nothing better is out there, it keeps what you have and tells you so.

![To do: each thing with its fix, and a status once you've clicked](docs/images/problems.png)

### ✨ Every file nicer to watch
- **Chapters** for files that have none, named from what's actually said (*Smart Chapters*, local Whisper + Ollama), or evenly spaced at scene changes.
- **English subtitles** made from the soundtrack, for files that have none, or only picture subtitles a Roku can't draw.
- **Skip "Previously on…" and "Next time on…"** with Jellyfin's own Skip button.
- **Skip markers of its own**: intros, credits, recaps and previews, found by Curatarr in libraries with Smart Chapters. If you also run Intro Skipper, its plainly wrong guesses are hidden, each one undoable.
- **The right audio first**: tracks labelled in the wrong language are relabelled, and the real English track becomes the default.
- **Audio every TV can play**: films and episodes with DTS, TrueHD, FLAC or Opus sound get an AC3 copy beside the original, so a Roku or TV plays them directly instead of stumbling over conversion.
- **Playback trouble noticed**: when a TV is given up on a few minutes in, more than once, Curatarr lists the file in To do with what's likely wrong, and gives it a TV-friendly audio track when the audio is the cause.
- **Audio for web browsers**: Chrome and Firefox can't play AC3 or DTS, so files browser viewers are about to watch get a stereo AAC track, and the Curatarr plugin points browsers at it. TVs keep their surround track.
- **The film's own soundtrack first**: when a release makes the director's commentary or the audio description the default track, the film's soundtrack becomes the default instead.
- **English first**: when a release makes another language the default track and the file also has English, Curatarr listens to confirm it, then makes English the first and default track, with nothing re-encoded, for players that only follow the first.
- **Seeking that works on Roku**: files whose seek index sits where Roku players don't look are rebuilt (nothing re-encoded), so skipping ahead doesn't start the episode over.
- **Posters in your language**: a new release that arrived with only a foreign poster gets one in your language once TMDB has it, and a wide tile or logo in another language is swapped too.

The picture is never re-encoded; the only thing ever encoded is an extra audio track, with the original kept beside it. Chapters and subtitles wait until you switch them on. The checks run from the start, but anything that would change a file waits for your OK until you make that fix automatic.

![Care: what Curatarr has done for your library so far](docs/images/chapters.png)

### 🖼️ Posters starring your household
Give any title your own poster: upload one, or drop a folder of pictures and Curatarr matches each to its title. Curatarr can even write the prompts for an image-making AI to make them, in batches, with the two of you cast as the leads of your favourite films. With the Curatarr plugin, a poster can be for chosen accounts only: you see yourselves on the Roku, the kids' account sees the usual art. Each title's original art is handed to the AI as a reference, so the new pictures keep the film's feel. And favourite ribbons put a gold star and Sam's face on the posters of what someone else in the house loves. The original is always kept, one click away, and **Pictures** is a wall of them all: click one for full screen, step through the rest, or let the slideshow show them off.

![Pictures: every poster made for the library, each opening full screen](docs/images/pictures.png)

### 🎉 Fun facts the whole household will argue about
Which film swears most per hour? Which show says "I love you" most? Who talks longest without a pause, and what's each show's catchphrase? **Fun facts** ranks your library by what's actually said in it, all per hour or per minute so a long-running show doesn't win just by being long. Handy, too, for finding the films that don't swear at all when the kids are around.

![Fun facts: superlatives from what's said in your films and shows](docs/images/fun.png)

### 🔎 Find the episode where someone said *that line*
Search every transcript for a quote or a topic and jump straight to the episode, with the lines around it and the timestamp. Put words in "quotes" for the exact line; matches are highlighted.

### 📱 On your phone, for the whole household
Everything works on a phone. Household members sign in with their own Jellyfin accounts and can browse, search and say *Keep*; only administrators can approve deletions or change settings.

<p align="center"><img src="docs/images/overview-phone.png" alt="Curatarr on a phone" width="270"></p>

## Feature list

Everything Curatarr does, at a glance. **On** means it works as soon as Curatarr is connected; the rest are a switch away in Settings. [How it works](docs/FEATURES.md) has the detail behind each one.

### 💾 Space and cleanup

| Feature | What it does | Default |
|---|---|---|
| [Leaving Soon](docs/FEATURES.md#cleanup-is-driven-by-free-space) | Titles about to go count down on their poster, home-screen card and backdrop in Jellyfin, and gather in a Leaving Soon collection. Playing any of it saves it. | **On** |
| [Free-space cleanup](docs/FEATURES.md#cleanup-is-driven-by-free-space) | When a disk runs low, the titles nobody has touched for longest go first, only as many as needed. | Set a disk to watch |
| [Household settings](docs/FEATURES.md#what-the-households-choices-change) | Seerr requests stay until whoever asked has watched; favourites and rewatches go to the back of the line; what an import list added goes first. | **On** |
| [What goes first](docs/FEATURES.md#what-goes-first) | Your own rules keep titles longer or let them go sooner, by director, list, genre or who added them. | Add a rule |
| [Seasonal shelves](docs/FEATURES.md#what-the-households-choices-change) | Halloween films stay through October, Christmas ones through December; optionally they come back for their season. | **On** (return: Off) |
| [Leave after watched](docs/FEATURES.md#leave-after-watched-and-never-compress) | One last watch, then it goes: Leaving Soon starts once it's been watched. Also settable from a remote through the API. | Per title |
| [Compression first](docs/FEATURES.md#compression-first) | While Tdarr or another transcoder still has work queued, low space waits for it instead of marking titles Leaving Soon. | Off |
| [Never compress](docs/FEATURES.md#leave-after-watched-and-never-compress) | Lists the files Tdarr or another transcoder must leave alone: ones you flag, and favourites if you like. | Per title, season or episode |
| [Shrink instead of delete](docs/FEATURES.md#shrink-instead-of-delete) | Swaps a big copy of a film you keep for one half the size, only if one exists. | One click |
| [Library by space](docs/FEATURES.md#library) | Every film and show by what removing it would free, with who has watched it. | **On** |
| [Disk forecast](docs/FEATURES.md#disk-forecast) | When each disk runs low at this week's pace, and what would go first. | **On** |
| [Last call](docs/FEATURES.md#last-call) | Films nobody has watched in a while get a "Last call · ♥ to keep" banner and a Jellyfin collection, a few a week, before Leaving Soon; a heart in any app keeps one. | Off |
| [Dry run](docs/FEATURES.md#before-anything-is-deleted) | Shows what would be removed, and why, without removing anything. | **On** for every library |
| [Delete in any Jellyfin app](jellyfin-plugin/README.md) | Marks a film Leaving Soon instead of deleting its file behind Radarr's back; removes a show through Sonarr, files and all. | With the plugin |

### 📺 What to watch next

| Feature | What it does | Default |
|---|---|---|
| [One season ahead](docs/FEATURES.md#tv-one-season-ahead) | Finish an episode and the rest of the season, and the next, are requested from Sonarr. Shows nobody continued stop downloading. | **On** |
| [Only the latest episodes](docs/FEATURES.md#tv-one-season-ahead) | For news and talk shows: a show keeps its newest few episodes, and the oldest is deleted each time a new one arrives. Set on the show's page. | Off |
| [Add films and shows](docs/FEATURES.md#tv-one-season-ahead) | Find a title and choose how much of it to keep, without opening Sonarr or Radarr. | **On** |
| [Downloads](docs/FEATURES.md#tv-one-season-ahead) | What's being fetched, how far along it is and what's airing this week; cancel one, or ask for a different copy. | **On** |
| [Still looking](docs/FEATURES.md#tv-one-season-ahead) | What's wanted and can't be found, with a way to stop searching for it, by hand or after a time you choose. | **On** (stops only when asked) |
| [Pick a copy](docs/FEATURES.md#tv-one-season-ahead) | Choose the exact copy of a film or episode from what can be found. | One click |
| [Lists](docs/FEATURES.md#tv-one-season-ahead) | The lists that add titles by themselves: what's on each, and a switch. | **On** |
| [This Week](docs/FEATURES.md#tv-one-season-ahead) | News and talk shows gathered in a Jellyfin collection. | **On** |
| [Always something to start](docs/FEATURES.md#tv-one-season-ahead) | Every show keeps its first few episodes; ones that never arrived are searched for once. | **On** |
| [What's next is ready first](docs/FEATURES.md#continue-watching-and-whats-next) | The next episodes of shows people are watching get their chapters, subtitles and skip markers before the back catalogue. | **On** |
| [Finished at the credits](docs/FEATURES.md#continue-watching-and-whats-next) | Something stopped in its end credits, or after its last line with only the ending left, is marked watched, so it leaves Continue Watching. | **On** |
| [Collections and suggestions](docs/FEATURES.md#collections-and-suggestions) | The film series you have part of, and films ranked by how well they fit what the household favourites. | **On** |
| [Picks for each person](docs/FEATURES.md#picks-for-each-person) | A private Jellyfin playlist for each account of ten unwatched films matched to what they've favourited and finished, on every Jellyfin app, Roku included. | Off |
| [Find Favorites](docs/FEATURES.md#collections-and-suggestions) | Someone favourites a film in a series, and the rest of the series is added to Radarr and searched for. | Off |

### 🛠️ Bad downloads, caught and fixed

| Feature | What it does | Default |
|---|---|---|
| [File problems](docs/FEATURES.md#problems-burned-in-subtitles-and-broken-files) | Burned-in subtitles, files cut short or cut off, decoding errors, films that go quiet. | **On** (asks first) |
| [The wrong show](docs/FEATURES.md#shows-that-are-another-show-with-the-same-name) | A namesake (a remake, a foreign show) filed under your series. | **On** (asks first) |
| [Misfiled episodes](docs/FEATURES.md#episodes-filed-under-the-wrong-episode) | An episode Sonarr filed in another's slot is moved back, when what's said in it agrees with its download's name. | **On** (asks first) |
| [Failed imports](docs/FEATURES.md#problems-burned-in-subtitles-and-broken-files) | Completed downloads stuck in Sonarr or Radarr can be blocklisted and retried from To do. | **On** (manual action) |
| [English dubs](docs/FEATURES.md#english-dubs) | Listens to films sold as English dubs: relabels wrong tracks, makes real English the default, replaces ones with none. | **On** (asks first) |
| [No English to be found](docs/FEATURES.md#films-with-no-english-audio-that-cant-be-put-right) | A film an import list added with no English audio, and no English copy anywhere, is deleted through Radarr and kept off its lists. | Off |
| [Wrong episodes](docs/FEATURES.md#recaps-previews-and-skip-markers) | Flags an episode whose dialogue fits another episode's summary. Experimental. | Off |
| [Automatic fixes](docs/FEATURES.md#automatic-fixes) | The fixes above happen by themselves when Curatarr can be confident, each switchable. Until then, each problem waits on To do with a button to fix it. | Off |
| [Replace checks first](docs/FEATURES.md#replace-checks-first) | A file is only deleted once a better copy is confirmed to exist. | Always |

### ✨ Every file nicer to watch

| Feature | What it does | Default |
|---|---|---|
| [Chapters](docs/FEATURES.md#chapters-and-subtitles) | Chapters for files that have none, named from what's said (local Whisper and Ollama) or spaced at scene changes. | Off until you choose |
| [Subtitles](docs/FEATURES.md#chapters-and-subtitles) | English subtitles from the soundtrack (Whisper large-v3-turbo, every line kept), for files with none, or with only picture subtitles a Roku can't draw; each line timed from its words, at the reading speed you choose. | Off until you choose |
| [Recaps and previews](docs/FEATURES.md#recaps-previews-and-skip-markers) | "Previously on…" and "Next time on…" get Jellyfin's Skip button. | With Intro Skipper or the plugin |
| [Better skip markers](docs/FEATURES.md#recaps-previews-and-skip-markers) | Intros widened to the footage the season shares, end credits starting where the lettering does, recaps running to the intro or the fade after them; plainly wrong guesses hidden. Each change undoable; films have none. | With Intro Skipper or the plugin |
| [The film's own soundtrack first](docs/FEATURES.md#playing-smoothly-on-every-device) | A commentary or audio description set as the default track gives way to the film's soundtrack. | **On** (asks first) |
| [English first](docs/FEATURES.md#playing-smoothly-on-every-device) | A track heard to be English becomes first and default over another language's |
| [Custom posters](docs/FEATURES.md#custom-posters) | Your own poster for any title, and its wide tile, background, logo and banner, uploaded or picked up from a folder (or made by an AI from prompts Curatarr writes), with the originals kept to restore. | One click |
| [Posters for one account](docs/FEATURES.md#for-everyone-or-for-chosen-accounts) | A poster only chosen accounts see, in every app (Roku included); everyone else keeps the usual one. | With the plugin |
| [Favourite ribbons](docs/FEATURES.md#favourite-ribbons) | A gold band with a star and Sam's face on what someone favourited (and "★ Sam" on its page), shown to the accounts you choose; NEW for a week, "♥ Household favourite" for everyone's, and on favourite episodes too. | Off, with the plugin |
| [Make them with an AI](docs/FEATURES.md#make-them-with-an-ai) | Prompts in batches for an image-making AI agent, with each title's plot, original art for reference and file name, and your household cast as the leads where it suits. | One click |
| [Generate with AI](docs/FEATURES.md#generate-with-ai) | Curatarr makes the pictures itself, on a local image model (through ComfyUI) or Codex's image tool, on this computer or another: matching sets, your household as the cast, titles checked for spelling, every picture reviewed before it goes on, and library-wide batches for what's missing. Benchmarks compare the engines. | Off until a [worker](docs/ARTWORK.md) is set up |
| [Your pictures](docs/FEATURES.md#your-pictures) | Every picture made, laid out to show people: each title's original beside every version made for it (who sees which), compared full screen side by side, as a wipe or with a held key, a slideshow, and keyboard shortcuts throughout. | **On** |
| [Posters in your language](docs/FEATURES.md#collections-and-suggestions) | A new release that arrived with a foreign poster gets one in your language once TMDB has it. | **On** |

### ▶️ Plays smoothly everywhere

| Feature | What it does | Default |
|---|---|---|
| [The right copy and track for each device](docs/FEATURES.md#playing-smoothly-on-every-device) | Each player is pointed at the copy and audio track it plays as it is, instead of having Jellyfin convert. | With the plugin |
| [Audio for web browsers](docs/FEATURES.md#playing-smoothly-on-every-device) | A stereo AAC track beside AC3, E-AC3 and DTS, for the files browser viewers are about to watch. TVs keep their surround. | **On**, with the plugin |
| [Audio every TV plays](docs/FEATURES.md#playing-smoothly-on-every-device) | An AC3 copy beside DTS, TrueHD, FLAC or Opus, so Rokus and TVs don't stumble over conversion. | Off |
| [Playback trouble](docs/FEATURES.md#playback-trouble) | Files a TV keeps being given up on a few minutes in are listed with what's likely wrong, and given a TV-friendly audio track when the audio is the cause. | **On** |
| [Seeking on Roku](docs/FEATURES.md#seeking-on-roku) | Files Roku can't seek in are rebuilt (nothing re-encoded), so skipping ahead doesn't start over. | **On** (asks first) |
| [Subtitle tracks](docs/FEATURES.md#subtitle-tracks) | Subtitle tracks in languages you don't keep are removed from MKV files (nothing re-encoded), so players can't pick the wrong one. | Off |
| [Makes room for viewers](docs/FEATURES.md#sharing-the-machine-with-playback) | Measures CPU, GPU and who's watching, and backs off when someone starts a stream. | **On** |

### 🎉 Just for fun

| Feature | What it does | Default |
|---|---|---|
| [Search what was said](docs/FEATURES.md#search-what-was-said) | Find the episode where someone said *that line*, with the timestamp. | With transcripts |
| [Fun facts](docs/FEATURES.md#fun-facts) | Which film swears most per hour, which show says "I love you" most, each show's catchphrase. | With transcripts |

### 👥 For the whole household

| Feature | What it does | Default |
|---|---|---|
| [Jellyfin sign-in](docs/FEATURES.md#signing-in-and-who-sees-what) | Everyone signs in with their own Jellyfin account; household members can browse, search and say Keep, only administrators approve deletions. | **On** |
| [Library](docs/FEATURES.md#library) | Every show and film in Jellyfin, filtered by recently watched, favourites, never watched, recently added or custom posters, for anyone or one person. | **On** |
| [Guided setup](docs/FEATURES.md#guided-setup) | Goes from nothing to a first download, one question a page, testing each answer. | One click |
| [Does it all work?](docs/FEATURES.md#does-it-all-work) | Tests every step from finding a copy to watching it, and says what's wrong and what to do about it. | One click |
| [Ignored libraries](docs/FEATURES.md#ignored-libraries) | A Jellyfin library Curatarr doesn't manage (home videos, a private library) is left alone entirely. | Per library |
| Phone-friendly | Every page works on a phone, in light or dark. | **On** |
| [API and metrics](docs/API.md) | Status and counts for home dashboards, a read-only API key, and metrics. | **On** |

Nothing re-encodes the picture. The only thing ever encoded is an extra audio track (AAC or AC3), and the original is always kept beside it.

## Safe to point at your real library

Curatarr was built on a real 8,000-file library and is careful by design:

- **Dry run is on by default** for every library. Curatarr shows what it *would* remove and why, until you switch that off, or tell Guided setup what to do when space runs low.
- **Deletions only go through Sonarr or Radarr**, after Curatarr rechecks playback, grace periods, the download queue and connection health. If anything can't be verified, nothing is deleted.
- **Replace never leaves you with nothing.** It confirms a better copy can be found before it deletes the one you have.
- **File edits never re-encode the picture.** Chapters and track flags are written in place with `mkvpropedit` (an MP4 gets its chapters in a checked copy, since it can't be edited in place). Removing language tracks, or adding an extra audio track (the one thing that encodes, and only that track), writes a copy that's checked before it replaces the original, which keeps every original track. One change is made to a file at a time, and one planned before another change landed is left for next time.
- **Everything is undoable or recorded.** Markers it hid can be restored, chapters it wrote can be removed (your originals are kept), and every action is in History with the reason.
- **It steps aside for viewers.** It measures CPU, GPU and who's watching, and backs off when someone starts a stream.

Known limits are listed in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md#known-issues).

## Install

| Your server | How | Guide |
|---|---|---|
| **Nothing yet** (Windows or Linux) | One install of everything: Jellyfin, Sonarr, Radarr, SABnzbd and Curatarr, already connected. | [Everything in one go](docs/EVERYTHING.md) |
| **Linux** (Debian, Ubuntu, Fedora, …) | Native install with systemd. Simplest, and the easiest way to use an NVIDIA GPU. | [Linux](docs/INSTALL.md#linux) |
| **Linux** with Docker | Docker Compose, with PostgreSQL included. | [Docker on Linux](docs/INSTALL.md#docker-on-linux) |
| **Windows 10 / 11** | Docker Desktop (WSL 2). | [Windows](docs/INSTALL.md#windows) |
| **macOS** | Docker Desktop, following the Windows steps in Terminal. Not regularly tested; the AI features run on the CPU. | [Windows](docs/INSTALL.md#windows) |

Quick start on Linux, when you already have Jellyfin with Sonarr or Radarr:

```bash
git clone https://github.com/Copas/Curatarr.git curatarr-release
cd curatarr-release
git checkout v0.3.1
sudo EXTRAS=chapters-gpu ./scripts/install.sh   # or leave EXTRAS out for library management only
```

Then open `http://<your-server>:8787` and sign in with a Jellyfin administrator account. The [first-run checklist](docs/INSTALL.md#first-run) walks you through connecting Jellyfin, and Sonarr and/or Radarr.

## Learn more

- [How it works](docs/FEATURES.md): cleanup and acquisition rules, sign-in, chapters, skip markers, dubs, problems, playback, search and fun facts in detail.
- [Installing, upgrading and backing up](docs/INSTALL.md)
- [API, dashboards, logs and metrics](docs/API.md)
- [Developing Curatarr](docs/DEVELOPMENT.md) and [design decisions](docs/decisions/)

## License

[MIT](LICENSE)

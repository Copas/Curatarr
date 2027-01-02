# Changelog

## Unreleased

- **Test cleanup.** Settings → Cleanup → Test cleanup pretends the disk is nearly full, or that a few TB more were added, and shows what would go, in order, why, and what would happen to it. Try other settings beside your own before saving them, see what's left alone and why, and look up where one title stands. Nothing is deleted, marked or saved. It takes the place of Cleanup preview, which only listed titles for the settings already saved.
- **"Dry run" is now "Allow Curatarr to delete files".** It was named like a test, but nothing was tried until the disk really was low; what it does is stop Curatarr deleting or replacing files. It works as before, and your choice is kept (dry run on is now No).
- **Cleanup follows the order you chose.** With films and shows on the same disk, *What goes first* in Settings → Cleanup was ignored: watched films went before ones nobody had ever watched, whatever was chosen. The order now applies to every library on the disk.
- **A film watched lately isn't cleaned up to make room.** Shows were already left alone for a while after someone watched, but a film seen last night could be picked. One that was finished is now safe for 30 days (*Days a finished movie is safe from cleanup*), so others in the house get to it, and one only started for as long as *Movies count as unwatched after* says.
- **Trim big shows first, then finished movies.** A new choice in *What goes first*, "Big unwatched shows, then finished movies". A few big shows nobody has watched are cut back to the episodes you always keep, by size and how long they've sat there; then films someone has finished go, and films nobody has seen last. Of films that have waited as many months, the oldest release goes first.
- **What you've watched is kept for good.** Curatarr now keeps its own record of who watched which film or episode, how often and when. Jellyfin forgets a title's history some months after it's deleted, and a title that came back started again at nothing. History → Watched lists it all, with what's no longer here, and downloads it as a spreadsheet. Pick a person to see theirs, and narrow it to what they watched to the end or to their favorites, which are kept the same way. What Curatarr already knew is copied in at the first sync, deleted titles included.
- **Shrink a show.** A show's page → Actions → Shrink swaps the seasons you tick for copies half the size or smaller, where they exist. Shows often take most of the disk, and only films could be shrunk. Your files stay until the smaller ones are here; an episode without one keeps what it has.
- **Download straight from a search.** Library → Add has what to keep, quality, folder and a Download button beside each title, so adding one no longer takes a second page, and the rest of the results stay. What you already have now stands out, with its size; a grey line in the details was easy to miss.
- **A deleted film says so.** Its page still offered Shrink, Pick a copy and the rest until the next hourly sync, and never said it was gone. It now says when it was deleted and has a way to add it again.
- **Find what nobody watches.** Library → By space opens with ready-made lists, each with how many titles and how much disk: never watched, and watched 3+ months, 6+ months or 1+ years ago but not since, biggest on disk first. It took two choices hidden under More filters before. **Here for** narrows either view of Library by how long titles have been here, and a click on a column heading sorts by it.
- **Which Usenet accounts, and whether you need a VPN.** Guided setup and [EVERYTHING.md](docs/EVERYTHING.md) now name a few providers and search sites to start with, and answer the VPN question (normally no). They said what the two accounts were but not where to get them, and that many search sites have a free level to try, when a free membership often can't download.
- **A title's pictures are one set.** On its page, the poster, wide tile, background, logo and banner are shown together once, with a button for each person: press a name to give them the whole set or take it away. **Reset to the originals** takes everything off for everyone, and can be undone. It all happens in place; before, each picture had to be removed for each person, one page load at a time. Pictures → Setup has a reset for all of a title's pictures too.
- **Shrink could replace a whole season with one special.** A Christmas special whose name looked like the whole season's was put in place of every episode in it, and the episodes were deleted. One video now never replaces several separate episodes, and anything Sonarr objects to other than the copy being no upgrade leaves the files as they are.
- **A map of what fills your disk.** Library → Map shows every title as a block the size of what it takes, coloured by how long since anyone watched it, so the big things nobody watches stand out. Press one for its details, and to Shrink or Remove it there and then, or open a show to see its seasons.
- **Free-space cleanup finds the disk by itself.** Turning it on asked for a disk path, though Sonarr and Radarr already say which folders each library is in. Leave it blank and Curatarr measures the disk each library is on; Settings → Cleanup shows which it found and how much is free. Guided setup used the first folder's disk for everything, which was wrong with films and shows on different drives.
- Cleanup and download settings keep what you typed when a save is refused. Everything went back to how it was, and had to be filled in again.
- A long row of choices at the top of a page goes on to a second line. On a computer it ran off the side, with nothing to show there was more.
- History's filters apply as soon as they're changed, as Library's do. Choosing a person seemed to do nothing until Filter was pressed.
- Buttons and fields side by side line up again: Filter on History and Preview on Cleanup preview sat lower than the fields beside them, and some rows on Workers, the Look picker and two cards in Settings were uneven.
- In Library → By space, a title that can't be picked says why under its name, with its tick box greyed out. The box was missing, and the reason pushed the row's Reset button out of line.

## 0.4.0 (2026-12-30)

0.4.0 makes Curatarr the one app to open. Add films and shows, watch them download and pick another copy here, without going to Sonarr or Radarr. Someone starting from nothing can install everything in one go and be guided to a first download.

- **Everything in one go.** For someone starting from nothing: one command installs Jellyfin, Sonarr, Radarr, SABnzbd and Curatarr with Docker, on Windows or Linux, already connected to each other. You choose one name and password for both Jellyfin and Curatarr, and Guided setup goes straight to the two Usenet accounts. Films and shows can go on any drive or a network folder. The tools for chapters, subtitles, skip buttons and bad-file checks are included, as is Curatarr's Jellyfin plugin. New, and not yet tried on many computers: see [EVERYTHING.md](docs/EVERYTHING.md).
- **Guided setup.** Settings → System → Guided setup takes someone new from nothing to a first download, one question a page: connecting the apps, where to keep things, what Usenet is and which two accounts it takes, picture quality, and what happens when space runs low. Each answer is tested before it's saved, and what's wrong is said in plain words. It introduces Sonarr, Radarr and SABnzbd to each other, which used to mean copying addresses and keys between them, and SABnzbd turning the others away with only "Unable to connect" to go on. What's set up already is left alone.
- **Add films and shows from Curatarr.** Library → Add finds a title through Sonarr and Radarr, and you choose what to keep of a show before anything is downloaded: the start and more as it's watched, only the latest episodes, or everything. Added in Sonarr, a show was given its usual first episodes before its own rules could be set.
- **Downloads.** Library → Downloads shows what Sonarr and Radarr are fetching, how far along it is and what went wrong, and what's airing this week. Cancel a download, or ask for a different copy, without opening either.
- **Still looking.** Downloads lists what Sonarr and Radarr want and haven't found, so you can see whether something you added made it. They searched for everything for ever; now you can stop one title or many at once, look again later, or have Curatarr stop by itself after a time you choose.
- **Pick a copy.** A title's page → Actions → Pick a copy lists what Sonarr or Radarr can find for a film or an episode, in plain words, and downloads the one you choose, even one they'd refuse. The copy you have stays until the new one is here. Episodes are listed by name and date, the newest specials first.
- **Does it all work?** Settings → System → Does it all work? tests every step from finding a copy to watching it: whether each app answers, the search sites and the download app, the folders, and whether Jellyfin has what's in them. What's wrong is said in plain words with what to do about it, and a button where Curatarr can do it.
- **Keep only a show's latest episodes.** For news and talk shows: on a show's page, under Actions, choose how many. New episodes are downloaded as they come out, and when one arrives the oldest is deleted, watched or not. Nothing goes before a newer one is in, and favourite episodes and ones someone is partway through stay. It works for daily shows too. Until now Curatarr could only keep a show's first episodes, so it looked for a weekly show's from decades ago.
- **This Week in Jellyfin.** Shows that keep only their latest episodes, such as news and talk shows, are gathered in a Jellyfin collection called This Week, so they're easy to find. Settings → Household turns it off.
- **Choose what goes first when space runs low.** Settings → Cleanup → What goes first has rules that keep titles longer, or let them go sooner: by director, import list, genre, or whether a person or a list added them. "Keep 1 year longer" counts a title as watched a year later than it was, and rules add up. The page shows what would go first now and what your rules saved. A single title can be kept longer on its own page.
- **Lists.** Library → Lists shows the lists in Radarr and Sonarr that add titles by themselves, what's on each and what's already here, and turns one off or on.
- **Skip buttons switch themselves on.** Curatarr now turns on its skip buttons in Jellyfin when its plugin is connected and Intro Skipper isn't installed. They were off until you found a setting in Jellyfin's plugin page, so uninstalling Intro Skipper could leave you with none. It does this once: switch them off and they stay off.
- **Pages have the same name on a phone and a computer.** Phones shortened some tabs, so one page could go by two names: Collections was Sets, and Subtitles was Subs.
- On a phone, Settings → Connections no longer runs off the screen when the webhook steps are open.
- A History entry's own page says when and how it ended in words, as the list does.
- With Docker, `CURATARR_SESSION_COOKIE_SECURE` and `CURATARR_LOG_LEVEL` in `.env` now work. The install guide said to set the first behind HTTPS, but `compose.yaml` never passed either on.
- Adding a film that's really a special of a show you have says so, with a way to get the special instead. Such a film can wait for ever, as copies are only shared as an episode.
- A finished download whose show or film was removed meanwhile is deleted by itself, with *Blocklist downloads that can't import* on in Settings → Automatic. To do used to say it "no longer belongs to one clear title" and offer nothing. One Curatarr can't place gets a Delete button.
- A show's page no longer says it's waiting for episodes that haven't aired yet, or that the show no longer keeps.
- A title just added shows its poster and summary from Sonarr or Radarr until Jellyfin has it. Its page showed a broken picture and said Jellyfin couldn't be reached.
- Pages stay inside a phone's screen. On a show's page the Leave after watched choices ran off the side, and the page scrolled sideways; a few other pages were slightly too wide.
- Adding a show that was in the library before starts it afresh. Episodes numbered differently since could still be listed as on disk, and ones that were there before weren't downloaded again.
- A title's page says when Curatarr added a film for you. One Find Favorites had added was said to be added by hand.
- History says "Episodes deleted" when only some of a show's episodes went. It said the show was reset to its first episodes.
- The pages and guides no longer describe skip markers as corrections to the Intro Skipper plugin's: Curatarr finds them itself, and that plugin isn't needed. One page still said Curatarr's own intro finder was on trial. The comparison with Intro Skipper shows only while it's installed.
- The guides were checked against Curatarr as it is now. They used some page names from before 0.3.0, and none said how to get the skip buttons that replace Intro Skipper's: [how to](docs/FEATURES.md#recaps-previews-and-skip-markers).

## 0.3.1 (2026-12-29)

Skip buttons no longer need Intro Skipper: Curatarr finds intros and credits itself and keeps its own list, so that plugin can be uninstalled. Every episode's credits are checked again in the background after updating.

- **Skip Credits no longer needs Intro Skipper.** Curatarr now finds credits it used to miss: ones in faint grey lettering, ones split in two by studio logos (the button came up to a minute and a half late), ones in a file whose picture ends before its sound, and ones in large titles over the show's pictures, by the music the season's credits share. Intro Skipper's markers for episodes whose file Sonarr doesn't know are now kept as well.
- **Skip Credits no longer skips a silent last scene.** When the credits' music began under the last scene, the button showed there. It now waits for the credits themselves. Every episode's credits are checked again in the background.
- Uninstalling Intro Skipper no longer confuses later checks. With it gone, Curatarr could take the credits and intros it had placed itself for Intro Skipper's, and check or replace its own work.
- Episodes Intro Skipper knows nothing about get their skip markers too. Curatarr ticked them off without looking, which also happened to any episode it reached in the minutes after Intro Skipper was uninstalled. It now carries on by itself, and goes back to episodes it never really checked.
- Fewer "database is locked" failures while skip markers are checked. After moving an episode's credits, Curatarr kept everything else from saving while it looked for the intro, and other jobs gave up and had to try again. It now saves first, so a check that stops halfway doesn't leave a second marker behind either.
- **Trouble playing says what was seen, not what's wrong.** To do said a file was "likely" failing, and could blame Jellyfin converting a file that was sent as it is, because it mixed up the tries. Now it says someone stopped early, that no error was seen, how each try went, whether they stopped at the same spot, and what could be behind it, HEVC video in a browser included.

## 0.3.0 (2026-12-26)

0.2.0 could do a lot, spread over many pages. 0.3.0 makes it easy to find your way around, and much lighter to run.

- **A new layout.** Home, To do, Library, Pictures, Care, History and Settings, down the side or along the bottom of a phone. Everything that needs you is one list, the library is one page, and any setting is found by typing a word.
- **Pictures, full screen.** The wall of posters is the front page; look through every version, compare with the original, or play a slideshow, in random order if you like.
- **Faster and lighter.** Title pages open at once, searching what was said takes megabytes of memory instead of gigabytes, and the hourly sync does a fraction of the work.
- **Kinder to the household.** Leaving Soon can be undone from a title's page, To do says who had trouble playing a file, and jobs make way when the media share is busy with someone's film.
- **Better skip buttons**, for competition shows, end credits with a song, and scenes after the credits.

Nothing was taken away, and every old address still opens the right page. Updating adds some database indexes (a second or so), and the search fills its new index over the first few minutes.

### Everything that changed

- Pictures can be shown in random order, the slideshow included. The order stays put while you look through them; press **Random** again to shuffle.
- To do says who had trouble playing a file, so you can ask them what went wrong. It named only the device. Trouble already listed gets a name too, if it happened in the last 30 days.
- A clearer menu. Finding things meant knowing whether they were under Overview, Review, Library, Enhance or Activity, with pictures three levels down. The menu now runs down the side with an icon for each part: Home, To do, Library, Pictures, Care, History and Settings (on a phone, tabs along the bottom, with the rest under More). Problems, English dubs and Wrong episodes moved from Enhance to To do, beside the titles waiting for a decision, and custom posters have a place of their own. Every page keeps its address, so bookmarks work.
- A title's page opens straight away. It waited for Jellyfin's summary, for Radarr's or Sonarr's answer about where the title came from (every ten minutes that meant reading every film on Radarr's import lists) and, after each button press, for a slow count of films with no English audio. It now shows what Curatarr knows at once and fills in the rest as it arrives. Marking a film or deleting it no longer checks every Leaving Soon poster in Jellyfin first, only that film's.
- **Mark as Leaving Soon** says what it does, and can be undone. The button on a film's page was called Remove, and once pressed it vanished and left only Delete. It now gives way to the date the film goes and **Undo**; a show marked in Library has Undo on its page too.
- Buttons don't outstay what they do. Reset to minimum was still offered for a show already at its minimum or being reset, Fix and Keep for files already set to be fixed, and Check again and Listen again after they'd been pressed. Each now says what's happening instead.
- Searching what was said no longer takes gigabytes of memory. The first search after a start read every transcript into the web app and kept it there: with 10,000 transcripts that was 9 GB and a minute and a half's wait. The words now live in a small index on disk that the worker keeps up to date, so searches answer in about a second or less and the web app stays small. After updating, the index takes a few minutes to fill, and the search says how many transcripts are still to come.
- The hourly look at Jellyfin, Sonarr and Radarr does far less work. It looked up every episode in the database one at a time, and again for each account; now each show's are read together. On a library of 60,000 episodes Curatarr's own part of it went from a minute to under ten seconds.
- Fewer "database is locked" failures. While looking for an episode's intro, or moving a recap's end in the file, Curatarr kept everything else from saving, for up to three and a half minutes at a time, and other jobs gave up. It now saves first.
- One unexpected error no longer stops the worker, which threw away any chapter or subtitle jobs it had under way. It tries again 15 seconds later and says so.
- Lookups in the history are faster as it grows, and pages listing files no longer read each one's saved chapter preview.
- Reading a private playlist asks its owner first. Every account was tried in turn, each half hour, and each refusal was logged as an error.
- Any setting can be found by typing a word. Settings were spread over eight tabs, some with names that gave little away, so changing one meant remembering where it was. Settings now opens on a list of all of them: type "roku" or "notice" and only what matches stays, and its link goes straight to it. Each page also says how things stand, such as what's connected and whether dry run is on.
- Settings pages have plainer names: Integrations is Connections, Acquisition is Downloads, Retention is Cleanup, Household choices is Household, and Operations and Setup share System. A few rules are worded more clearly too. The old addresses still work.
- Pictures opens on the pictures. The menu led to a page of settings, and the Gallery's front page opened a title's page instead of the picture you clicked. Now the wall of posters is the front page, any picture opens full screen, and the arrows or swiping go through all of them, every version included. **Seen by** shows what one account sees, **Change** goes from a picture to where it's changed, and logos and banners have their own walls. The ten tabs are five: Your pictures, Make, In progress, Looks and engines, and Setup.
- Care says what's running right now at the top, and lists only what's left to do instead of a row of zeros.
- Full screen on a phone, comparing side by side no longer puts the original under the buttons.
- New installs can't pick up versions of `certifi` or `filelock` with known security holes (an old `certifi` trusts a certificate authority whose keys were stolen). Updating Curatarr already installs newer ones.
- Library is one page. Browse titles, Free up space and Shows by size listed the same films and shows three ways. Now there's one list, as posters or **By space** (what each title takes, what letting it go would free, who last watched it), with one set of filters and sorting for both. Tick titles in either to mark them Leaving Soon, or, new, to never remove them. Only the titles you changed are redrawn, so your place in a long list stays. The old addresses open the matching view.
- To do is one list. What needed you was spread over Review, Problems, English dubs and Wrong episodes, each laid out differently. It's now one page of short rows: the title, what's wrong, its buttons, and a Why that opens in place with everything known about it. Filters at the top narrow it to making space, bad files, language, episodes or pictures, and the old addresses open it already filtered. Buttons work without reloading the page. Films whose dubs Curatarr has already put right moved to Care → Audio.
- Keep, Snooze and Never purge answer faster. Each one checked the Leaving Soon banner of every title with Jellyfin before the page came back; now only the title you decided about.
- One number for everything that needs you. The menu's count covered only titles waiting for a decision; it now covers problems, dubs, wrong episodes, new pictures and failed jobs too, and Home says the same number. What Curatarr is already putting right by itself isn't counted. It also updates as soon as you press a button on Home or Problems, instead of at the next page.
- Home is shorter. It leads with what needs you, then what's leaving soon (with posters), what Curatarr is working on, space, and what's been added and watched. Downloads that didn't import and files people had trouble playing are listed there too. The tables of cleanups, downloads and decisions moved to History.
- History has quick filters for cleanup, downloads and what went wrong, says how each entry ended in plain words, and shows how much a cleanup freed. On a phone each entry is stacked instead of scrolling sideways.
- A link to the sign-in page can't send you to another site. A tab hidden in the address got past the check on where to go after signing in, so a crafted link could open a look-alike page once you'd typed your password (and one with a line break gave a server error).
- Empty size limits and disk paths on Settings → Cleanup say "Not set". They said "Same as review mode", which has nothing to do with them.
- Curatarr's subtitles keep their names. Renaming a single file in Sonarr also renames every subtitle file of the show, so Curatarr no longer recognised its own, took them for someone else's and couldn't improve or remove them; with two copies of an episode, one copy's subtitles could even land on the other. Curatarr now knows its files by their contents and puts their names back, including ones renamed before.
- Files named as the wrong episode are renamed. A special that downloads numbered as a season episode (a recap, say) can be put right in Sonarr yet keep its old file name, and Jellyfin goes by the name, so it showed two copies of the finale and no special. Curatarr now compares every file's name with the episode Sonarr has it as and has Sonarr rename the ones that differ. It's part of Settings → Automatic's misfiled-episodes switch; with that off, or when the name may be the one that's right, they're listed on Problems.
- A replaced file doesn't come back from another indexer. Replace blocklisted the release, but Radarr and Sonarr's blocklist only covers the indexer it was grabbed from, so the next search could download the same upload from another one and the problem file was back the next morning. Replace now also adds the release to a release profile for that film or show alone, which covers every indexer and however each one writes the name.
- Two-line burned-in subtitles count. A subtitle on two lines (and Korean's taller, denser letters most of all) was measured as too tall to be subtitles, so a film with Korean subtitles burned in was only "unsure" and never listed or replaced. Two lines now count. Films the check was unsure of are checked again.
- Previews on competition shows get a skip button. Bake-offs and pottery contests announce theirs with a bare "Next time…", which Curatarr didn't count, since on its own it's everyday dialogue ("maybe next time", "see you next week"). Now it counts in the last two minutes of an episode, when it starts what's said rather than ending a sign-off, and either a clip after it is said in the next episode or the local model agrees it's a preview. The narrator talks over those clips, so they rarely match word for word. A bare "next week…", mostly a host's sign-off, still needs the clip. "Here's a sneak peek at next week's episode" counts too. Episodes where no preview was found are looked at again from their saved transcripts.
- Curatarr makes room on the media share for people watching. Its playback pause watched only the processor and graphics card, which a stream Jellyfin plays directly hardly uses, so jobs went on reading whole files from the share however busy it was. While someone watches, Curatarr now times a small read from the file being played each cycle; when the share reads at under 4 times what the streams need, jobs wait, and History says so. Care → Progress shows the share's latest speed and the week's slowest.
- Wide tiles and logos in your language too. Posters in your language only looked at the poster, so home rows of wide tiles (My Requests, Continue Watching) still showed a Spanish or Portuguese title on a film whose poster was English: TMDB often has a wide tile only in the language of the country that made the film. Curatarr now checks each title's wide tile and logo as well. One in another language is swapped for one in Jellyfin's metadata language when TMDB has it. A wide tile with none in your language gets one of the title's backgrounds instead (pictures with no lettering), or its poster on a blurred copy of itself, and a logo gets one without lettering in any language when there is one.
- Skip Credits comes back on shows whose end credits have a song. Its lyrics were heard as people still talking, so the credits marker was hidden ("dialogue runs to the end") or its start pushed back, on hundreds of episodes: anime, Adventure Time, and dramas that close on a song. Words heard while credits are on screen no longer count as talking. Episodes whose credits were hidden or moved for talking are checked again.
- Skip Credits stops before a scene after the credits. A credits marker ran to the end of the episode, so pressing it skipped a scene after (or in the middle of) the credits too. When people talk once the credits text has gone, the marker now ends there.
- Deleted films no longer leave empty folders behind. Radarr can fail partway through removing a film's folder after it has already reported success, and Jellyfin then lists the leftover as a bare folder tile. A couple of minutes after each film is deleted, Curatarr now looks: an empty folder is removed, and one that still has files in it is kept and noted in History.
- Credits skips start where the credits do on shows with dubbing credits. Credits in parts (the show's own credits, then a streaming service's logo on black, then cards for each dub) were taken to start at the dubbing cards, a minute or more late, so Skip Credits came up long after the credits had begun. Parts a short spell of black apart now count as one. Episodes are checked again for this.
- Recaps on competition shows get a skip button. A narrated recap ("a parish councillor took on a builder…") splices in only a few words from each contestant, too few to tell where it ends, so the episode got no recap skip. When it runs into a teaser of the episode before the titles (its last lines are said again later on, which a drama's cold open isn't), the skip now runs from "Previously on" to the titles, teaser included. Episodes are checked again for this.

## 0.2.0 (2026-11-28)

0.1.0 was the cleanup engine on its own. 0.2.0 turns Curatarr into the household's librarian: it decides what goes when space runs short, with everyone's say, and makes every file nicer to watch on every device. The release candidates below say what changed, week by week; this is the whole of it.

**Keeping the right things on disk**
- **Leaving Soon**, everywhere people look: a countdown on the poster, the home-screen card and the background, a Jellyfin collection, and Delete in any Jellyfin app goes through Radarr and Sonarr (a film is marked Leaving Soon first, a show is removed) instead of deleting it behind their backs (with the Curatarr plugin for Jellyfin). Playing a title or Keep saves it.
- **Cleanup driven by free space**, with **Compression first** (waits for Tdarr or another transcoder), **Shrink instead of delete**, a **disk forecast**, and **dry run** on by default.
- **The household's choices count:** Seerr requests stay until watched, favourites and rewatches go to the back of the line, import-list arrivals go first, **seasonal shelves** keep Halloween and Christmas films through their season, **Leave after watched** for one last watch.
- **Last call:** films nobody has watched in a year get a "Last call · ♥ to keep" banner and a collection, a few a week, before Leaving Soon; a heart in any app keeps one.
- **TV one season ahead:** finish an episode and the rest of the season is requested; shows nobody continues stop downloading, and every show keeps its first few episodes.

**What to watch next**
- **Picks for each person:** a private Jellyfin playlist of ten unwatched films matched to what each account likes, in every app, Roku included.
- **Film series and suggestions:** the series you have part of, **Find Favorites** to complete a favourite's series, and suggestions ranked by the household's taste.
- **What's next is ready first:** episodes people are about to watch get their chapters, subtitles and skip markers before the back catalogue.
- **Finished at the credits:** something stopped in its end credits counts as watched.

**Every file nicer to watch** (local Whisper and Ollama, nothing leaves the machine)
- **Chapters** named from what's said, for files that have none or only useless ones.
- **Subtitles** for files with no English ones, transcribed by Whisper large-v3-turbo with every line kept, each line timed from its words, at a chosen reading speed; downloaded subtitles that are out of sync are re-timed.
- **Skip markers:** "previously on" and "next time on" get Jellyfin's skip button; Intro Skipper's intros are widened to the footage the season shares, end credits start where the lettering does, and plainly wrong guesses are hidden, each undoable. Curatarr keeps every marker itself and the plugin gives them to Jellyfin, so they carry on once Intro Skipper is uninstalled.
- **Search by what was said**, and **Fun facts** ranking the library by what's said in it.

**Bad downloads, caught and fixed**
- **File problems:** burned-in subtitles, files cut short or cut off, decoding errors, with Replace that only deletes once a better copy is confirmed.
- **The wrong show**, **misfiled episodes**, **failed imports** and **English dubs** that aren't English, each fixed automatically when Curatarr can be sure (Settings → Automatic), or listed for you.
- **No English to be found:** a film an import list added with no English audio, and none anywhere, is deleted through Radarr and stays off the lists.
- **Playback trouble:** a file a device keeps giving up on a few minutes in is listed with what's likely wrong, and gets a TV-friendly audio track when the audio is the cause.

**Plays smoothly everywhere**
- Each device gets the copy and audio track it plays as it is; stereo AAC for browsers and AC3 for TVs that need it; the film's own soundtrack and English first; files Roku can't seek in rebuilt; unwanted subtitle tracks removed. Nothing is ever re-encoded.
- Curatarr measures CPU, GPU and who's watching, and backs off when someone starts a stream.

**Pictures**
- **Custom posters** and the rest of a title's pictures, for everyone or for chosen accounts; **favourite ribbons** with who favourited; **posters in your language**; pictures **made with an AI**, locally through ComfyUI or with Codex, with your review before anything changes; a **Gallery** sets each original beside every version made for it, to compare full screen.

**For administrators**
- Household accounts that can Keep, Snooze or Never Purge; History of everything done and why; one progress bar for all background work, with honest time estimates; **Pause all work**; **Browse titles** with filters; **ignored libraries** for ones Curatarr doesn't manage; a read-only API and webhook endpoints (docs/API.md).

### Since 0.2.0rc143

- Fix: making the Gallery's smaller copies ahead of time asked Jellyfin, on every pass, for each title's original banner, wide tile and background, and most titles have no banner: over half a million failed requests a day. A title found to have none of a type is now asked again a day later.
- Fix: checking an episode for a "previously on" recap kept the database locked while the series' other transcripts were read (half a minute on a long series), so other jobs waited or failed meanwhile.
- Fix: where a title came from stopped being recorded for older titles. Each worker cycle took the 40 newest titles without a record, and deleted titles (or ones Radarr or Sonarr no longer had) never got one, so once there were 40 of them the same titles were asked about every half minute (well over 100,000 failed requests to Radarr a day) and no other title had its turn. Deleted titles are now skipped, and one Radarr or Sonarr doesn't have is asked about again a day later.
- Fix: re-placing an episode's skip markers under newer rules kept the database locked while the credits' pictures were read (a minute or more), so other jobs failed with "database is locked" meanwhile. The change is saved first now. The same happened while a file was rebuilt after its chapters or audio were changed in place (half a minute or more); the database is no longer held through that either.
- Fix: two background jobs meeting a new file at the same moment could both try to create its record, and the second one's whole run failed. It now uses the record the other made.
- The Gallery is quicker to flip through. Full screen showed each picture's file itself (a poster is kept at up to 2000 × 3000, a megabyte or more); it now loads a copy the size of the screen, and the pictures either side, with their originals, are loaded ahead. On a title's page, the next titles' pages and pictures are loaded while you look, and put in place when you move on. The worker makes the Gallery's smaller copies ahead of time, rather than each being made the first time it's shown, and an original fetched from Jellyfin is no longer rewritten (and its copies made again) each day when it hasn't changed. Opening a Gallery page also no longer asks the database for an account's name once per picture.
- The Gallery, rethought for comparing. A title's page now sets its original beside every version made for it, one type of picture at a time, each captioned with who sees it: it used to show only one account's picture, so the others couldn't be compared. Full screen, any picture can be compared with its original side by side, as a wipe, or by holding O, and the way you compare is remembered. Keyboard shortcuts throughout (? lists them): arrows between pictures and titles, ↑ ↓ for a title's other pictures, 1–9 to open one, / to find a title. Before & after and the one-type views show every version too, with a count.
- Where a title came from: the import lists that have a film or show are now noted when it's added to Radarr or Sonarr, not only once its file is in Jellyfin. A film can wait weeks for a file, and by then a trending or upcoming list had often dropped it, so it was called "Can't tell" (or, before that, "Added by hand").
- Browse titles keeps loading as you scroll, rather than 48 titles a page with Next.
- A film with no English audio, when no English copy can be found, is now deleted through Radarr straight away rather than given a Leaving Soon notice (Settings → Automatic, renamed to match). Films already marked Leaving Soon that way are deleted too.
- A title that's Leaving Soon now says on its page how it got there: the cleanup rule that chose it and why, or where it was marked (the title page now records who), with the date.
- Browse titles has filters: Show (recently watched, favourites, never watched, recently added, custom posters) and Whose (one person, or anyone).
- A film or show with custom posters now shows them in turn with Jellyfin's own on Curatarr's pages (Library, Recently added, Review, Search and the rest), always in the same order, turning over like a card every 3 to 6 seconds: each account's own poster (accounts given the same picture count once), and the original when a custom poster for everyone replaced it. With reduced motion on, the poster stays put.
- Fix: Library → Browse titles listed titles already gone from Jellyfin (deleted, no files left), with blank posters. They're no longer listed.
- Fix: a film or show added to Radarr or Sonarr long before Curatarr looked at it was said to be "Added by hand" whenever no import list had it any more, though lists like trending or upcoming turn over and may have brought it. It now says Curatarr can't tell, and titles already marked that way are looked at again.
- The "Deletion is on for every library" notice no longer sits at the top of every page: deleting is the normal state, so only a dry run (nothing removed) is still announced there.
- Fix: subtitles re-timed again after the timing rules changed weren't recorded as Curatarr's own, so the next pass took them for a file someone had edited and checked them all over again.
- Ignored libraries: a Jellyfin library Curatarr doesn't manage (a private or home-video library) can now be ignored entirely, on Setup → Libraries (not a collections library: its titles are the other libraries' own, and ignoring it would ignore them too). Curatarr used to reach into such libraries anyway: their films' skip markers were cleaned up, and what was played from them showed in Recently watched, could be marked finished at the credits, and was watched for playback trouble.
- English dubs: a dub that falls back to the film's own language for a few scenes (dubs are often made from a shorter cut, and the release fills the missing scenes with the original audio) now gets English subtitles for just those scenes. The dub check used to sample five points, so it missed them. The whole English track is now listened to, in 30-second pieces, and each stretch in the original language is translated and written beside the film as forced subtitles (`Film.en.forced.srt`), which players show on their own. Films checked before are listened to in the background, two a run, what's up next first. A subtitle file Curatarr didn't write is never replaced.
- Skip markers work without Intro Skipper: once it's uninstalled from Jellyfin, Curatarr notices (within ten minutes), stops sending changes to it and reading from it, and keeps every marker in its own store, which the Curatarr plugin gives to Jellyfin. Curatarr's own intros, credits, recaps and previews carry on as before.
- Fix: a title requested in Seerr shortly before it arrived could be marked "Added by hand" on its page, because Curatarr reads Seerr's requests only once an hour. It now records the title again once the request has been read.
- Fix: without a Seerr connection, a title's page said it was "Not requested in Seerr" and "Added by hand", which Curatarr couldn't know. It now says Seerr isn't connected ("Requested or added by hand"), and records it again once Seerr is connected.
- Fix: a film's "This copy arrived ." line was blank on every title page (the date, why it's here and where it came from were all missing). It now says when it arrived, what found it and on which indexer ("Radarr's automatic search found it on an indexer"), with the release name underneath.
- Fix: clicking a title in search results flashed "Couldn't search what was said" while the title's page loaded (leaving the page cancels that search). The warning now shows only if the search really failed.
- Fix: TV-friendly audio skipped files with Opus sound, which Roku players get sent as it is and play with the sound cutting out. Opus now gets an AC3 copy like DTS, TrueHD and FLAC; files already in the library are picked up by the sweep.
- Fix: after Curatarr rewrote a file (a TV-friendly audio track, removed languages, chapters), Jellyfin dropped its skip segments and only asked for them again in its Media Segment Scan, up to 12 hours later, so the episode had no skip buttons meanwhile. Curatarr now starts that scan a couple of minutes after a run of rewrites.
- **Playback trouble**: Curatarr notes each go at playing a film or episode from Jellyfin's sessions (device, how it played, the file's formats), and when a device gives up on a file a few minutes in, twice within a day, it's listed on Enhance → Problems with what's likely wrong. When the audio is the cause and TV-friendly audio is on, the file gets an AC3 track first in line, whatever its audio is. Several files sharing a format on one kind of player are called out.

- **Reviewing a banner or logo no longer shows a broken picture.** Most titles have no banner or logo in Jellyfin, so the "Now" beside a new one couldn't load and showed a broken image. It shows "No banner in Jellyfin yet" (or logo) now, in that picture's shape.
- **Segments Curatarr hid stay hidden in its own store.** Intro Skipper lists the segments it hides too, and Curatarr's copy took them as shown, so once Curatarr's plugin served them, an intro or credits Curatarr had replaced would have come back beside its replacement (65 episodes). They're kept hidden now, and every episode's segments are read again.
- **Then the first episode of each show nobody has started.** After what people are in the middle of, the likeliest thing to be watched next is the start of something new, so the first episode of each show nobody has played comes next in every queue, ahead of the rest of the library.
- **Every kind of work does what you'll watch next first.** Replacing burned-in subtitles, checking the library's own subtitle files and checking films' dubs went through the library in their own order, so an episode you were about to watch waited until they reached it. They now take what's playing and what people will watch next first, like the rest of Curatarr's work.
- **What you're about to watch is checked again first, for real.** A new rule's recheck goes to the episodes up next first, but one checked again in the last six hours (for an earlier rule) was left waiting, so the episode you were watching that evening was among the last. Up next, the wait is 15 minutes.
- **Recaps that end on the last episode's cliffhanger are skipped to the end.** A recap ends at the fade to black after its last line quoted from earlier episodes, looked for up to 25 seconds on. FROM's recaps end with the previous episode's last scene, about 30 seconds past that line, so their skips stopped short (S4E2, E8, E9 by half a minute). It's looked for up to 35 seconds on now: three more of the hand-checked sample land right, none run later. Recaps are checked again.
- **Reading Intro Skipper's segments no longer stops partway.** The one-time pass that reads every episode's skip segments stopped for good at the first episode Intro Skipper never analysed (it answers "not found"), taking that for Intro Skipper not being installed. Such episodes are now skipped.
- **A recap's skip covers the studio logos before it.** When nothing is said before "Previously on…" and it comes within the first 30 seconds, the skip now starts at the beginning instead of after the logos (FROM S4E6's started after 15 seconds of MGM logos). A cold open someone speaks in is still kept. Recaps are checked again.
- **A player left paused no longer counts as someone watching.** A paused player goes on checking in with Jellyfin, so a browser tab left paused on a film for two days counted as someone watching the whole time: the plugin update waited for nobody to be watching and never came, and Curatarr held back its heavy work. A session paused for 10 minutes is now idle. Curatarr still won't change a file that's open in a paused player.
- **Intros and credits whose recheck gave up are placed again.** Rechecking an episode, Curatarr puts Intro Skipper's original marker back before placing its own; when Intro Skipper's own analysis had replaced that marker, putting it back failed and the recheck gave up, yet the episode counted as done. It was left with Intro Skipper's uncorrected intro (starting late, ending early: FROM S4E5 among 86 episodes) or credits. Now Intro Skipper's current marker stands in; a recheck that can't reach Jellyfin is tried again; and a marker of Curatarr's that Jellyfin no longer shows is placed again. Episodes with an intro are checked again.

## 0.2.0rc143 (2026-11-19)

Where titles came from, titles kept for being in a playlist, the poster check and Picks seeing the whole library, and the first steps to retiring Intro Skipper.

- **Curatarr keeps every skip segment itself** (a first step to retiring Intro Skipper). Intros, credits, recaps and previews still go to Intro Skipper as before, and are now recorded by Curatarr too; a one-time background pass reads every episode's segments from Intro Skipper, including the intros only it found. Nothing you see changes yet: Curatarr's Jellyfin plugin will give Jellyfin these segments next.
- **The poster check and Picks see the whole library.** Asked for every film, Jellyfin folds the films in a collection into the collection unless told not to, so the poster check saw 851 of 1,981 titles, and Picks never suggested a film that's in a collection. Both now ask for every film.
- **Where each title came from is recorded.** The title page worked out where a title came from each time it opened, so the answer changed as import lists did and never said when. Now it's noted once, soon after the title arrives (which import list, who requested it, what Curatarr did, or added by hand), leads the page's "Where it came from", and shows under each poster in Overview's Recently added. Titles already in the library are filled in once, marked as worked out afterwards.
- **Posters kept by the first check are checked again.** The first pass that remembered each poster ran before posters in Jellyfin's other shape could be recognised, so it marked foreign ones as fine, and a poster marked fine is only checked again when it changes. A change to how posters are matched now checks every title again, straight away.
- **Titles in a playlist are kept from automatic cleanup.** A film in someone's Jellyfin playlist, or a show with an episode in one, is skipped by space-saving and inactivity cleanup while it's there, and its page says so. Removing it yourself still works. Curatarr's own Picks playlists don't count. A new household choice, on by default.

## 0.2.0rc142 (2026-11-18)

Fixes from a day of watching: recap skips that stopped short, foreign posters Jellyfin kept in another shape, Picks playlists on Jellyfin 12.4, forms on phones, and intros on studio shows.

- **Intros stop at the title card on studio shows.** The check that keeps an intro from running on over a studio set counted a picture as a set only when it turned up 30 or more times an episode; The Ricky Gervais Show's studio turns up 16 to 27 times, so some of its intros still ran 10 seconds into the show. Title sequences measured turn up at most 12 times, so the line is 15 now; episodes with an intro are checked again.
- **Picks playlists update again on Jellyfin 12.4.** Jellyfin 12.4 refuses the call that replaces a playlist's contents when it comes with an API key, so each person's Picks playlist stopped changing, and Curatarr retried every few minutes. Playlists are now updated entry by entry, which Jellyfin accepts.
- **Old subtitles are remade again.** Subtitles made with older settings are remade one at a time, but the first in line was an episode whose file had gone: it was queued, closed as missing, and queued again every 20 seconds, so no other subtitles were remade behind it. Episodes without a file are left out now.
- **Forms behave on phones.** Compact fields and the header search were under 16px, so Safari on an iPhone zoomed in every time one was tapped; on touch screens they're 16px now. The sign-in username, server addresses, paths and folders no longer get capitalised or spell-corrected by phone keyboards. And the webhook token field told password managers nothing, so one could fill in your saved Jellyfin password and save it as the token; it's marked as a new secret now, like the API key field.
- **Recap skips that stopped short, or never appeared.** A recap is recognised by the lines it quotes from earlier episodes, but an episode that came with good subtitles was never transcribed, so a recap of it matched nothing: FROM S4E2's skip stopped after 19 seconds of a 1:44 recap. Those episodes are now read from their English subtitles (a sidecar file or a track inside). And Whisper sometimes guessed an English episode's language wrong from a studio logo and music, writing the whole episode out in French, so its recap couldn't be found at all (FROM S4E3); transcripts now use the language the audio track is tagged with, and wrong ones are made again. Every episode's recap is checked again. Reading a subtitle track reads the whole file from the share, so like the chapter jobs it waits while someone is watching (the first version didn't, and starved a stream).
- **Foreign posters Jellyfin kept in another shape are recognised.** Jellyfin keeps some posters at 1000x1426, a crop of TMDB's 2:3; compared squeezed into one shape, the same picture looked like none TMDB offered, so a Polish or Chinese poster stayed as if picked by hand. The posters are now cut to the same shape before comparing, and every poster TMDB offers is compared, not the first 60.

## 0.2.0rc141 (2026-11-18)

A week of polish: the pages rebuilt on the browser's own features without Bootstrap, intros that start and end where the titles do, title pages that say what a title is and who's watched it, and a sweep through the running services' own logs.

- **An intro no longer runs on over a show's studio set.** Since intros were extended to where the titles' pictures stop being the season's, a show set in the same studio every episode (The Ricky Gervais Show) had its intro run on 15 to 40 seconds into the episode itself. A picture seen all through the other episodes, not once, now stops it; episodes with an intro are checked again.
- **Foreign posters on older titles are swapped too.** Posters in your language were checked only for titles released in the last year, and only once: an older show, or a poster Jellyfin changed after the check (a refresh, a new season), kept its Polish or Chinese poster for good. Every film and show is now checked, and checked again whenever its poster changes; a foreign poster further down TMDB's list than its 15 most liked is recognised too.
- **Pages load nothing from the internet.** Bootstrap's stylesheet came from a CDN on every page, unchecked; Curatarr now has its own (below), so pages look right with the internet down, and the browser is told to load nothing from any other site.
- **One way to update a page in place.** Eight scripts that redraw part of a page (live status, buttons that work without a reload, the title filter, search's "What was said") each pasted HTML in their own way, and not all kept what was open or typed. They now share one helper: whatever is redrawn keeps open sections, ticks, typing and the scroll position, and HTML with inline script in it is refused, so the browser can later be told to refuse HTML put into a page any other way.
- **Other sites can link to Curatarr, nothing more.** A page elsewhere could make a signed-in visitor's browser post a form to Curatarr or pull its pictures; now the browser's own word on where a request came from is checked first, and anything from another site other than following a link is turned away (Jellyfin and its plugin, which call Curatarr directly, aren't affected; other services on the same machine or home domain count as the same site). Pages also tell the browser to refuse HTML that didn't come through Curatarr's own check, and windows Curatarr opens can't reach back into it.
- **A tab in the background stops asking for news.** Enhance's activity card, Overview's sync line and the poster jobs pages asked Curatarr every few seconds even in a tab nobody was looking at; they now wait until the tab is in view again, and catch up at once.
- **Light or dark follows your device.** Curatarr was dark unless switched, whatever the phone or computer was set to. With no choice saved it now follows the device's setting, and changes with it (an evening switch to dark, say). The sun/moon button still picks the other one; switching back to the one your device uses clears the choice, so the page follows the device again instead of being pinned. Works before any script runs, so a page never flashes the wrong colours.
- **Pages open faster and change smoothly.** Pointing at a link (or starting to press it) fetches its page, so it opens at once when clicked, and moving between pages cross-fades instead of flashing white (not when reduced motion is on). Only fetched, never run early; files, pictures and links opening a new tab are left out, and pressing any button clears what was fetched, so a page never shows things as they were before. Chrome and Edge fetch early; Chrome, Edge and Safari cross-fade; other browsers change pages as before.
- **Notes in the corner can be read and dismissed.** The notes after a button that works in place ("Approved", "Couldn't do that") vanished after a few seconds, even mid-read, with no way to close them, and could sit under other things. They now sit above everything, each has a Dismiss button, they stay while pointed at or focused, focus goes back where it was when one is dismissed, and screen readers are told each one. Tooltips stay up while the pointer is on them, so they can be read with a magnifier.
- **Skip Intro no longer stops a few seconds before the titles end.** On some shows the theme music stops before the titles do (Taskmaster's last shots, the end of The Simpsons' titles), and Skip Intro landed in the middle of them. The intro now runs on while every episode shows the same pictures, and stops where they differ, so an episode's own title card or couch gag still plays. About one in five intros moves, most by under 5 seconds; episodes with an intro are checked again in the background.
- **A title's page says what it is and who's watched it.** It opens with its poster beside the plot, genres, years, age rating, community rating, length and tagline from Jellyfin, then each person's progress (a show's episodes played; a film finished, or where they stopped) and when they last watched, and a show's most recently watched episodes. Recent activity says what each playback was ("Sam finished it", "Alex stopped S2E3 at 31:05"), one line per person and day, instead of a row of identical "Playback received" entries.
- **Poster making waits for the real reset when ChatGPT's limit is days away.** When the limit resets on another day, Codex says "try again at Nov 18th, 2026 2:31 PM"; Curatarr only read times without a date, so it guessed an hour, asked again every hour (refused each time) and said it would resume in a few minutes. It now reads the date and waits until then.
- **Installing restarts the poster worker too.** A poster worker on the same machine kept running the code it started with until the machine rebooted, so its fixes never arrived. The installer now restarts it when it's running, as the systemd user service Posters → Workers sets up (or a system service of that name).
- **Over HTTPS, the sign-in cookie is host-only.** With `CURATARR_SESSION_COOKIE_SECURE=true` the cookie is now `__Host-curatarr_session`, which browsers accept only from Curatarr's exact address over HTTPS, so another service on the same domain can't set or replace it. Everyone signs in again once after updating; plain-HTTP installs are unaffected.
- **Links out don't say where they came from.** Following a link from Curatarr to another site (Jellyfin, a release page, IMDb) told it the Curatarr page you were on, Curatarr's address included; now nothing is sent. Pages also switch off features they never use (camera, microphone, location, payment and others), and can't have their links or forms pointed elsewhere.
- **Curatarr can go on a phone's home screen.** It now has a web app manifest and icons, so a phone or computer can add it as an app that opens in its own window, and the browser's bar takes the header's colour, light or dark. /favicon.ico answers too (it was a 404 in the logs). On a phone, a table wider than the screen shows a soft shadow at the edge there's more beyond, and Overview's poster reels have a scroll bar wide enough to grab.
- **The Gallery and poster pages load small copies of pictures.** Curatarr keeps its own pictures at full size (a background up to 3840 × 2160, about a megabyte or more), and every tile on the Gallery, Posters, a title's page and Review loaded that, dozens to a page. Tiles now get a WebP copy the size they're shown (a background tile drops from about 1.2 MB to 30–90 KB), made once and kept, with the browser picking the size for the screen; the full-screen viewer still shows the original. A title's own Gallery page loads its background first.
- **Overview's sync line follows a sync started with Sync now.** The line updated itself only for a sync already running when the page loaded; pressing Sync now redrew the page with a "Syncing" line that then never changed until the page was reloaded. It now updates itself however it got on the page, and offers the new numbers when the sync finishes.
- **A field that's wrong says so under it.** A number outside its range, or an Ollama address that isn't one, only showed the browser's bubble when the form was sent, or the server's notice at the top of the page. Now, once you leave the field (never while you're still typing), it turns red and says what's wrong under it, screen readers hear it once, and it clears as soon as it's put right. Text boxes for paths and picture styles grow with what you type, up to 15 lines.
- **Menus and confirm buttons behave like the browser's own.** Review's More menu, Pause all work and the buttons that ask first (Revoke, Mark Leaving Soon and others) opened inline and stayed open until clicked again: Escape and a click elsewhere did nothing, a menu could be cut off at the edge of the screen or covered, and its tooltips hid behind it. They now open above everything, beside their button and on screen, close on Escape or a click elsewhere with focus back on the button, and a menu's items can be reached with the arrow keys. A confirm box has its own Cancel. The picture viewers fade in and out.
- **Curatarr's own stylesheet instead of Bootstrap.** Pages used Bootstrap's 230 KB stylesheet with Curatarr's colours laid over it, two colour systems that kept disagreeing (the hard-to-read text fixed below came from that). A 28 KB stylesheet of Curatarr's own now covers what its pages use, under the same class names, with every colour defined once for light and dark. Pages look the same except: buttons, chosen tabs and checkboxes are Curatarr's blue rather than Bootstrap's; notices are tinted in Curatarr's colours; and tables and form fields match the cards in dark mode.
- **On/off settings are real switches in Safari.** They looked like switches everywhere but were checkboxes underneath; Safari now treats them as switches (other browsers as before).
- **A key shown in a notice is readable.** On a new install, Settings shows a generated key inside a light-blue notice in Bootstrap's pink, at 3.9:1; it now takes the notice's own text colour.
- **Curatarr no longer adds an intro over the story.** Some seasons reuse a piece of music under different scenes (a score cue in Ozark, Channel Zero, Sharp Objects), and Curatarr took it for a title sequence where Intro Skipper found none: Skip Intro then jumped 15 to 40 seconds of the episode. On one library, about 16 of 359 added intros were that. An intro Curatarr adds now has to look like titles: the same pictures as the rest of the season, its sound where the other episodes' intros are, or lettering on screen. Episodes with an intro Curatarr added are checked again, and those that fail lose it; Enhance → Skip markers → Intro comparison lists each one as not added, and why.
- **Text is easier to read in light mode.** Some of Bootstrap's built-in text colors were hard to read on Curatarr's light grey page: its yellow warning text ("Above High Water", say) at 1.6:1, links and its green and red text at about 4.2:1, where readable text needs 4.5:1. They now use Curatarr's own colors, which pass in both light and dark, and the blue accent and green are a shade darker in light mode.
- **Small inputs have their intended widths again.** The day boxes on Posters' ribbon settings, the picture picker for each account, the box on Reset unwatched and the select column on Free space had widths set inline, which the pages' security policy refuses, so they stretched across the page. The widths are now in the stylesheet.
- **Scrolling over a full-screen picture leaves the page behind it alone.** Scrolling on an open picture, or the dimmed page around it, scrolled the page underneath. In Chrome, Edge and Firefox it no longer does; Safari scrolls as before.
- **Background status checks give way to what you click.** Enhance's activity card, Overview's sync line and the poster jobs pages ask the browser to send their checks at low priority, so on a slow connection a page you click loads first.
- **Curatarr finds intros itself.** Intro Skipper misses some title sequences entirely (a show whose titles come several minutes in, a short one like Survivor's) and ends many early, cutting off the show's logo or credits on black at the end of the titles. Curatarr now finds the intro by the sound the rest of the season shares, tolerating the few bits two copies of the same music differ by (matching only identical sound broke off part way through titles). Where Intro Skipper found no intro, Curatarr adds its own; where both found one, the marker ends where Curatarr's does. Every episode is checked again in the background, each change is listed on **Enhance → Skip markers** with Undo, and its **Intro comparison** shows where the two disagree. Intros only Intro Skipper finds (a title sequence that changes every week, like The Simpsons') stay as they are.
- **Checking intros again no longer rereads the credits.** When only the intro rules changed, every episode's last six minutes were still read again to place the credits, about half a minute each, so going through the library took twice as long. The credits are now looked at again only when their own rules change, the file is replaced, or a check is asked for from the episode's page.
- **Skip-marker rechecks run several at a time.** Only five were kept waiting, and one job slot took all of them, so a library-wide recheck went two episodes at a time even with eight jobs allowed. Twelve are now kept waiting, in batches of three, so they spread over the free slots (still fewer while someone is watching).
- **The dub check works on a machine without NVIDIA's libraries.** Looking for the graphics card's libraries failed outright when they weren't installed at all, instead of finding none, so checking a film's audio language stopped with an error on installs without the GPU extras.
- **A picture already made since it was asked for isn't made again.** A job that waited days (behind the image tool's usage limit, or in a held-up batch) made its pictures once released, though a later job had made the same title's poster since and it was already on: a hundred titles' sets came back for review a second time. Now a waiting picture is dropped, with a note why, when a newer one of its type was made for the title, or one was put on by hand, after it was asked for.
- **Recaps nobody announces get Skip Recap.** Curatarr only marked a recap when someone said "Previously on…", so shows whose recap is a silent montage of clips (Channel Zero, Paradise, See) had none, and the guess Intro Skipper made was hidden as a cold open. Now an episode that opens with a run of lines quoted from earlier episodes counts as a recap; theme songs, a few chance matches and one earlier scene shown again (a cold open an earlier episode also has) don't. Episodes checked before are looked at again from their saved transcripts.
- **Approve all on Review.** A button at the top of Posters → Review approves every picture on the page at once, each for the accounts ticked under it, after asking. Only the pictures you can see are approved, never later pages; then the next ones load.
- **Pictures tried again after their batch finished are made.** A batch counts as done once its titles are queued and its jobs closed. Pictures from it tried again afterwards (after the image tool's usage limit, say) were never handed to a worker, and sat as Waiting with nothing to say why: hundreds of them on one server. Now only a paused batch holds its pictures back.
- **A replaced file gets its skip markers checked again.** When a better copy replaced an episode, Curatarr redid its chapters but kept what it had found in the old copy: its recap, "next time on" and Intro Skipper's markers. A different release has its scenes and credits at different times, so Skip Credits could come from Intro Skipper alone, unchecked. Now a new copy is checked like a new file.
- **The file check sees the picture in files that carry cover art.** Some releases include a cover picture as a second video stream, and FFmpeg looked at that instead of the film, found no frame, and the check for burned-in subtitles saw nothing to check.
- **The time left for chapter quality checks stops growing while other chapter jobs go first.** New chapter jobs take the worker ahead of them, slowing them to a trickle, and the estimate divided what was left by that trickle, so the number of days went up each day. Now it counts the chapter jobs ahead, then their pace on a recent day with the worker to themselves, and says why.
- **The file check finds holes in a file.** A download missing pieces can leave megabytes of blank data in the middle of a file, and the sound cut out there on a Roku with no way back. The file check decoded only six short points, so a 10-second hole between them passed. It now reads each file through once for blank stretches and lists any, with where they are, on Enhance → Problems. Files checked before are read again, a few at a time, what you'll watch next first, standing aside while anyone watches.
- **Posters → Jobs says when ChatGPT's usage limit resets.** While the ChatGPT plan's limit holds pictures back, the Posters pages say so at the top, with the time it resets and a countdown, and each waiting picture says the same. Before, it was a line on each picture with a 24-hour time, or the worker's "resets in about 2.3 hours", which went stale as the page sat open.
- **Skip Credits starts when the credits do, on shows whose credits are a name or two on black.** Those cards have too few letters to count as credit lettering, so the button came from Intro Skipper, often most of a minute late. A card on an otherwise black screen now counts. Every episode's credits are checked again, a few at a time, starting with what you're watching next.
- **A recap Curatarr hid stays hidden.** When Intro Skipper analyzes an episode again (after its chapters are rewritten, say), it brings back the recap it guessed, under a new id, and Skip Recap jumped over the opening scene of an episode with no "previously on". The credits recheck hides those guesses again, and a chapter job that hears no "previously on" now hides the plugin's guess too.
- **Episodes you're watching get Smart Chapters first, even when they came with chapters of their own.** A file that arrived with useless chapters (one "Chapter 01" for the whole episode, then "Credits") waits to be looked at again, a hundred at a time in no particular order. Pressing play moved its job to the front of the line, but there was no job yet, so a season being watched could go without Smart Chapters for days. Episodes someone is watching or will watch next are now looked at straight away.
- **The Gallery shows before and after.** Its new **Before & after** tab puts each title's original art beside the picture made for it, for posters, wide tiles, banners or backgrounds, so you can see how faithful each one is.
- **Review loads the next pictures by itself.** Once every picture on the page was approved, turned down or sent back, you had to click Next (and since those dealt with leave the list, Next skipped some). Now the next pictures load in their place.
- **The plugin's pictures can be fetched plain.** Adding `?plain=1` to a picture's address gives it as made, without the favourite ribbons, waiting marks and Leaving Soon banners drawn on for Jellyfin, for uses outside Jellyfin such as a desktop wallpaper (which showed a favourite's ribbon).
- **A reset time Codex names that has only just passed means minutes, not tomorrow.** Asked again a few seconds into the minute it said to try again, the worker read that time as the next day's and waited a whole day.
- **Codex reaching the ChatGPT plan's usage limit makes pictures wait instead of failing.** Codex reports the plan's limit ("You've hit your usage limit… try again at 6:09 PM") in its own output, which the worker didn't read, so every waiting picture used up its three tries in seconds and failed with only "Reading prompt from stdin…". Now the worker reads it, waits for the reset without using a try, and any other error Codex reports is shown on the picture.
- **Artwork jobs are listed in the order they're worked.** The list was newest first, so the next job up was often on a later page. Now the jobs being made come first, then the waiting ones in the order a worker picks them (moved to the front first, then oldest), then the finished ones, newest first.
- **A safety refusal is first retried from the film's own art, toned down.** The retry used to reinvent the picture as a new scene without the film's art, losing what made it recognisable. Now the first retry keeps the original art and asks for no nudity, gore or trademarked costumes; only if that's refused too is it made as an original take, and a third refusal stops.
- **A picture retried as an original take no longer says "no original art found".** After a safety refusal, the title's own art is left out on purpose; the note under the picture now says so.
- **A wide tile, background or banner made from a film's own art follows that art, not the poster.** It was given the original poster as well as its own original, and told to keep the new poster's costumes and look, so a wide tile could come back with the poster's people, outfits and poses. Now it gets its own original (the poster only stands in when there isn't one) and uses the new poster only so each person looks the same.
- **Pictures made from a film's own artwork cast only the people it shows, in its own style.** Everyone ticked used to be added, so a poster of one woman could come back with a man added in. Now only as many as the artwork shows people are used, matched by sex first and never twice. The artwork's style is kept too: an animated poster stays animated, with the people drawn to match.
- **Titles show their year in lists and pickers.** "Carrie (1976)" rather than one of three Carries, on Generate, Batches, Library, Review, Overview, Problems and the other pages that list titles. The year comes from Jellyfin, Radarr and Sonarr at the next sync.
- **Generate shows who's in the reference photos.** Instead of typing names, *Who's in them* lists everyone in the photos folder, each with their first photo, to tick (up to three). Changing the folder lists its people instead, and choosing a saved look ticks its cast.
- **Pages are quick again with the poster reels on Overview.** Each poster was fetched from Jellyfin at full size and re-encoded on every request; with Overview's dozens of posters that tied up the web server, so clicking to another page could take several seconds. Posters now come scaled down by Jellyfin (about 36 KB instead of 730 KB), passed through as they are, and kept for a few minutes.
- **Delete a film from its page.** *Delete now* on a film's page deletes it and its files through Radarr straight away (it asks first), instead of only marking it Leaving Soon. It works on a film already Leaving Soon too, and Never Purge and dry run still hold it back.
- **Each title's page says where it came from.** A Seerr request (and who made it), the import lists it's on, Find Favorites or a seasonal return, or, with none of those, most likely added by hand. For a film, it also says when this copy arrived, whether it replaced an earlier one and why, and what found it.
- **Overview shows what was watched and what arrived lately.** *Recently watched* has a box per person, most recent viewer first, with what they've played over the last two weeks from Jellyfin's activity log: the episode's name, the device, how long ago, and whether they finished it. Plays of a few seconds don't count. *Recently added* has two slowly drifting reels of posters, Shows and Movies, of what's new to the library (an upgrade or a replaced copy isn't new), each with a scroll bar to move it by hand (pointing at it pauses it).
- **Replacing a film for an English dub no longer deletes good copies for nothing.** With *Replace automatically* on, a French or Korean film with no English audio was replaced by whatever release Radarr would take next, which was just another French or Korean copy: the file was deleted, a release blocklisted, and the same would happen again to the next copy. The search now takes only a release whose name says it has English audio (DUBBED, ENG, English, Dual Audio); with none, the film is kept and listed as having no better copy. And only the release the file actually came from is blocklisted: a file imported by hand used to get some older, unrelated release blocklisted instead.
- **Bring back set-aside subtitles from the film's own page.** Subtitles the sync check set aside could only be brought back from Enhance → Subtitles, one long list. A film's page now shows a *Subtitles set aside* chip and, under Enhancements, the same card with *Bring back* and *Check again*; so does the file's own page (Preview and actions). Pressing it there keeps you on that page.
- **A foreign film's soundtrack isn't relabelled English on thin evidence.** The dub check heard two clips of a Serbian soundtrack as English and one as Croatian, decided the track was English and relabelled it (and the copies made for TVs and browsers). A label is now called wrong, where English is involved, only when no clip was clearly in yet another language.
- **People's subtitles for a foreign-language film are no longer set aside as out of sync.** Curatarr checks subtitles against its own transcript, but the transcript of audio in another language is Whisper's English translation, which never matches line for line: good subtitles were set aside and replaced by Curatarr's translation. Subtitles beside a film with no English audio are now kept as they are.
- **A director's commentary no longer counts as English audio.** With *English only* on, a film whose English-tagged track was heard as English lost its other audio. On one film that English track was the director's commentary, with no name on it to say so, so the film was left with nothing but the commentary. Curatarr now also measures how much of each clip it listens to is speech: a commentary talks all the way through, while a film's own soundtrack, dubbed or not, has quieter stretches. An English track with speech in at least half of every clip, and clearly more than the film's other audio, isn't taken for English audio, so nothing is removed and it isn't made the default. The dub check's own removal of other languages now also skips English tracks named as a commentary ("Commentary by…"): one film lost its French soundtrack that way and kept only a named commentary. Real dubs are handled as before. Serbian, Croatian, Bosnian, Bulgarian, Slovak, Slovenian, Macedonian, Estonian, Latvian, Lithuanian, Malay and Tagalog are now recognised too.
- **Movies have no skip markers.** Movies showed Skip Recap buttons, and Skip Intro and Skip Credits ones, none of which make sense on a film. Curatarr hid Intro Skipper's movie recaps, previews and intros only once, soon after a film was added, and kept its credits. Intro Skipper analyses films again later and adds a new recap (over the first minute or two of a film, from its black frames), which brought the button back. Now every kind of marker is hidden on movies, including credits, every film is looked at again each day, and films in libraries Curatarr doesn't manage (a mixed or home-video library) are covered too. Markers someone added by hand stay. Settings → Enhance → Skip markers → *Movies have no skip markers* turns it off. A film stopped in its end credits still counts as watched when it's stopped after its last line of dialogue.
- **A film that may have lost its ending is listed.** A copy whose picture ends about eleven minutes before the film does passed the file check: it ran longer than three quarters of the listed time, and nothing looked at the subtitles beside it. Now a file whose English .srt has lines more than two minutes past the end of the picture is listed on Problems as *Subtitles run longer*. Not when the subtitles also run past the film's listed length (they're for something else) or by PAL's 4% speed-up, and never replaced automatically: an earlier build of this replaced two good copies on its own.
- **Other work no longer fails with "database is locked" during the hourly reconcile.** Discovery left a small write (when a library was last scanned) uncommitted while it asked Jellyfin for the next library's first pages, and a show's details uncommitted while it asked Sonarr about it. SQLite has one writer at a time, so for 13 to 30 seconds every hour nothing else could write: background checks gave up, and a webhook from Sonarr, Radarr or Jellyfin arriving just then was turned away. Discovery now commits before every call to another service, and goes through a library's episodes in short batches.
- **Long database waits name the writer that held the lock, not the ones kept waiting.** The report timed each write from before it started, so one long hold was reported by every writer queued behind it as well; and it looked only 25 calls up, often not far enough to reach Curatarr's own code.
- **Old database backups are removed on upgrade.** The installer backs the database up before every upgrade and never removed one: a copy of the whole database per release, for good. It now keeps the newest ten (`KEEP_BACKUPS=20` keeps more, `KEEP_BACKUPS=0` all of them).
- **A Codex that hangs is ended at its time limit.** The artwork worker only looked at the clock when Codex printed something, so one that went silent held its picture, and the worker, indefinitely.
- **Docker: the services come back** after a crash or a restart of the machine (`restart: unless-stopped` in `compose.yaml`).
- **Buttons that work in place don't spin for ever when you've been signed out** (Overview, Problems): the sign-in page opens instead. When a click has to be sent the ordinary way, it goes to the button's own address.
- **Alt+Left on a title's Gallery page** goes back, as everywhere else, instead of also jumping to the title before.

## 0.2.0rc140 (2026-11-11)

A second sweep before the release: static analysis, a dependency audit, the web security hooks, the deletion and file-rewrite paths, migrations and the plugin.

- **Pillow 13.** The image library had twenty fixed decoder bugs (crafted images could crash or corrupt memory); Curatarr opens pictures from Jellyfin, TMDB, uploads and the artwork tools, so it now requires 13.0.0 or later, which the whole test suite passes with.
- **The development server answers on this PC only** (`python -m curatarr`); `CURATARR_HOST=0.0.0.0` opens it to the network. The installed service is unchanged.
- **Long database waits are logged with their real cause.** The report added in rc134 kept SQLAlchemy's own frames (an installed copy lives under a path that itself contains "curatarr"), so it never said where the write came from.
- Checked and found sound: every form post needs the session's token and refuses JSON bodies; token endpoints compare in constant time; household accounts are limited to their pages; the worker and plugin use their own tokens; cookies are HttpOnly and SameSite; nothing is run through a shell; served files come from the database, never a request; no template output is unescaped; a fresh database upgrades and downgrades cleanly and matches the models; deletions take a lease and re-read playback events before every destructive call; the Jellyfin plugin builds and its 36 tests pass.

## 0.2.0rc139 (2026-11-11)

- **Skip buttons show a moment early.** The recap, intro and preview markers Curatarr writes now start 3 seconds before the part they skip (Settings → Enhance → Skip markers, *Show skip buttons early*, 0-10 seconds), so the button is up in time to reach for the remote. Credits markers still start where the credits do. Intros Curatarr widened before are written again by the library-wide recheck. Intros Intro Skipper places itself follow its own *Intro Start Offset*.

## 0.2.0rc138 (2026-11-11)

- **Skip markers are checked again across the whole library, not just what's up next.** Five The Office episodes that share a file with the episode before (S04E01-E02 and the like) have no Jellyfin item of their own, so their check could never finish; someone was watching the show, so they were picked every cycle, about 3,000 times a day each. And while anything was up next, the rest of the library wasn't topped up at all, so only 444 of about 8,200 episodes had been checked the new way. Now an episode without its own Jellyfin item counts as checked, one checked lately waits six hours before it's tried again, and the rest of the library keeps a few checks queued every cycle beside what's up next.

## 0.2.0rc137 (2026-11-10)

- **Ignored hidden accounts are ignored everywhere.** With hidden accounts set to be ignored, Curatarr still read what they were playing: which app they used (so a hidden account watching in a browser had browser audio tracks made for its next episodes), what to prepare first, and whether something stopped in its credits counts as watched. None of those count an ignored account now; whether anyone at all is streaming, to hold back heavy work, still does.
- **Rebuilds no longer wait on files Jellyfin no longer has.** Each rebuild waits for Jellyfin to remake the file's scrubbing thumbnails, three at a time. A file replaced or deleted since kept its place for two days, holding up every rebuild behind it; it now frees it at once.

## 0.2.0rc136 (2026-11-10)

- **Browse titles filters properly as you type.** After the first letter, each search was sent with the previous one still attached, so the list stayed on the first letter's results and backspacing did nothing. Typing now narrows the list, deleting widens it again, and clearing the box shows everything.

## 0.2.0rc135 (2026-11-10)

A usability pass: the same thing looks and reads the same everywhere.

- **Counts agree.** The Review badge, the Review page and Overview count the same titles: those waiting for a decision. Recommendations from libraries set to recommend only, and snoozed or approved titles, are listed in sections of their own. The Problems page's count is its tab badge's.
- **One name per action:** **Replace** for a better copy, **Keep** to leave a file as it is, **Dismiss** to stop listing something, **Check again**. The Problems tab is Problems on phones too.
- **One look for titles, buttons and headings.** A title heading a row is bold in the text colour everywhere; inside a card the main action is the one blue button and the rest share one outlined style that follows the light theme; page sections share one heading style.
- **Plainer words.** **Sync now** replaces Overview's Discover and Reconcile buttons, which did the same thing; "Cleanup rules for this library", "Cleanup history", "Watched enough to count" and "this title's own cleanup rules" replace the policy jargon.
- **Browse titles is a poster grid** that filters as you type; the Library tabs drop a second Search (the header's search is the same page).
- **Settings → Integrations** keeps the four connections at the top; the rest are closed cards with a one-line summary and On/Off, open when something needs you, and a link to one opens it.
- The title page's action rows line up (what it is on the left, its button on the right), and the dry-run notice is on Overview as well as Review.
- The plugin's description in Settings says how Delete works now; README screenshots retaken.

## 0.2.0rc134 (2026-11-10)

A bug sweep of the logs and the database.

- **One change to a file at a time.** TV-friendly audio, subtitle tracks, default audio, seek repair and chapters each work in their own thread, and two sometimes rewrote the same file at once: both copies failed their checks (the file was left as it was, and the change was never tried again), or one replaced the file with a copy made before the other's change, undoing it (two episodes lost the browser AAC track that way; they get it again). Every change now holds the file's lock, and one planned before another change landed waits for next time. Changes that failed this way are tried again.
- **Watching a film and then deleting it in Jellyfin deletes it.** The report of the viewing that had just ended arrived a moment after the Delete and was taken as someone watching it again, so the delete was called off. Only playing it after it was marked counts now.
- **Credits markers aren't lost when one is corrected twice.** Jellyfin can go on listing a credits marker Curatarr has hidden; corrected again, hiding it a second time came back "not found", which was taken as a failure, and Curatarr removed its own new marker too, leaving some episodes with none. A marker that's already gone counts as hidden, hidden ones aren't corrected again, and episodes whose credits Curatarr corrected are checked again so any left without one get it back.
- **Spoken language found when the speech filter trips.** One episode's transcription failed in faster-whisper's language detection; it now falls back to the whole track.
- **Long database waits are logged with their cause.** "Database is locked" stopped a few background checks; a write held more than 10 seconds is now logged with where it started, to find the cause.
- Docs: Delete in Jellyfin is described as it works (a film Leaving Soon first, a show removed); tests no longer depend on the order they run in.

## 0.2.0rc133 (2026-11-10)

- **MP4 files get chapters.** Only MKV files were given chapters; MP4s were set aside as an unsupported container, so a film like that had no chapters in any app. An MP4 can't be edited in place, so Curatarr now copies it with ffmpeg with the chapters added (every track copied as it is, nothing re-encoded), checks the copy (same picture, sound and subtitle tracks, same length, the chapters read back) and only then puts it in place under the same name, never while it's being watched. Removing chapters and putting a file's own chapters back work the same way. MP4s set aside before go back on the backlog. AVI files still can't hold chapters.

## 0.2.0rc132 (2026-11-10)

- **Failed pictures say why, and can be tried again or cleared.** Library → Posters showed a count of failed pictures with no way to act on it; one night's outage of the image tool left 455 of them. The Jobs page now groups them by cause: the image tool finished without a picture (usually passing, so try again), hit its usage limit (try later), or was turned down (try a local engine, or let them go). Each group has **Try them again** and **Clear them**. Clearing changes nothing in Jellyfin; each title keeps the pictures it had.

## 0.2.0rc131 (2026-11-10)

- **The plugin banner goes within a couple of minutes of any Jellyfin restart**, including one done from Jellyfin's dashboard or by an update. While a plugin update waits, Curatarr checks every two minutes whether Jellyfin has loaded it. Before, it waited for its hourly reconciliation unless it had restarted Jellyfin itself.

## 0.2.0rc130 (2026-11-10)

- **Fixed: the plugin banner stayed after Jellyfin restarted.** After the restart Curatarr reconnected to the plugin, but went on saying the update was waiting until its next reconciliation, up to an hour later, beside the green "Restarting Jellyfin" message. It now notes the version Jellyfin loaded as soon as Jellyfin is back, and the banner goes.

## 0.2.0rc129 (2026-11-10)

- **The plugin-update banner says whether you need to do anything.** While Curatarr waits to restart Jellyfin itself, it said only "Curatarr restarts Jellyfin once nobody's watching", and its one button, Don't restart, was all but invisible. It now says "Nothing to do: Curatarr restarts Jellyfin by itself once nothing has played for 10 minutes", with **Restart now instead** and **Don't restart** buttons you can see.

## 0.2.0rc128 (2026-11-10)

- **Delete on a show in Jellyfin removes the show.** It used to mark the show Leaving Soon and only trim it to its first episodes, and refused outright when it was already that small, with Jellyfin's misleading "check write access" error. Leaving Soon means nothing for a show, so Delete now removes the whole series through Sonarr, files and all, and keeps it off Sonarr's lists. Never Purge and dry run still hold it back. Trimming a show is **Reset to minimum**, which is what the web menu's item says on a show (with plugin 0.10.0.0). Films are unchanged: Delete marks them Leaving Soon, and deleting again deletes now.

## 0.2.0rc127 (2026-11-10)

- **The Leaving Soon collection's picture shows the four titles leaving soonest**, redrawn as that changes. It was four titles in no particular order. The Last Call collection's picture does the same: Leaving Soon titles by their date first, then films in Last call by when they move on.

## 0.2.0rc126 (2026-11-10)

- **Delete in Jellyfin deletes straight away.** The delete was approved at once but carried out on the worker's next pass, about 20 seconds later, so the title seemed to stay. It now starts as soon as Delete is pressed. A deletion can't run twice when the worker reaches it too.
- **Fixed: a deleted film's History said its poster was restored, "trimmed to its always-keep episodes".** There's no poster to put back for a film that's gone; it's now let go quietly. That message is kept for shows, which are trimmed.

## 0.2.0rc125 (2026-11-10)

- **Fixed: Delete on a Leaving Soon title looked as if it cancelled it.** Deleting approves the notice, and Curatarr took the title's poster back to the original at once, without the Leaving Soon banner, for the moment before the film went. History also said "cleanup was cancelled". The banner now stays until the title is gone. A show trimmed to its always-keep episodes gets its poster back with a message saying the cleanup is done.

## 0.2.0rc124 (2026-11-10)

- **Fixed: some intros weren't widened because a longer stretch was taken for the intro.** The intro was the longest footage a season's episodes share early on. Some shows share a longer stretch after the titles (a studio set, a host's opening), which doesn't touch Intro Skipper's intro, so nothing was widened. On one panel show, four of seven episodes kept intros ending at 0:22 or 0:24 instead of 0:30. The intro is now the shared stretch that overlaps Intro Skipper's intro most. The labelled episodes score the same. Episodes checked before are checked again in the background, what's up next first.

## 0.2.0rc123 (2026-11-09)

- **Fixed: episodes coming up next waited days for their skip markers.** While a chapter backlog runs, skip-marker checks that would need a transcript made first wait, to keep the graphics card for chapter work. That held back episodes being watched too: a season someone was in the middle of still had Intro Skipper's short intros. Episodes someone is watching or will watch next now go ahead regardless.

## 0.2.0rc122 (2026-11-09)

- **Fixed: skip-marker checks stopped whenever chapter jobs filled the job limit.** One slot is meant to be kept for them, but when the machine got busy the limit dropped below the chapter jobs already running, and the slot was never started. Episodes waited hours for their intro, recap and credits markers, including ones being watched: an intro widened on one episode of a season was still Intro Skipper's on the next. The slot now starts regardless, and the next chapter job waits for the room.
- **An episode someone starts watching gets its skip markers checked within minutes.** Checks ran in batches of a hundred, so an episode that came up next waited for the whole batch. Batches are now ten.

## 0.2.0rc121 (2026-11-09)

- **Every card on Household choices starts closed.** Picks for each person opened by itself whenever picks were on.

## 0.2.0rc120 (2026-11-09)

- **Last call waits a year by default.** A film now needs 365 days unplayed before it gets a Last call, not 90; 90 days caught too many films people simply hadn't got round to yet. The number can still be changed.

## 0.2.0rc119 (2026-11-09)

- **Last call** (Settings → Household choices, off by default). Films nobody has played for a while (90 days) get an amber "LAST CALL · ♥ TO KEEP" banner on their poster and join a Jellyfin collection, "Last Call", a few each week (10), oldest first. Pressing the heart in any Jellyfin app keeps a film, and so do playing it, Keep and Never Purge. Otherwise, after 14 days it moves on to Leaving Soon, which is in the Last Call collection too. Every number can be changed, and the film libraries it looks at can be chosen. Favourited films, films with Never Purge, and films held for a request or a season are never picked.

## 0.2.0rc118 (2026-11-09)

- **Films already Leaving Soon get the import-list exclusion too.** rc117 added the Radarr exclusion only when it marked a film itself. A film with no English audio that was already Leaving Soon was skipped, so a list could add it back once it was deleted.

## 0.2.0rc117 (2026-11-09)

- **Films with no English audio that can't be put right go Leaving Soon** (Settings → Automatic, off by default). Radarr's import lists add films whatever their language, and a quality profile's "not English" rule only judges release names: one that doesn't name its language counts as English. A Spanish film came in that way. Once Curatarr has heard a film has no English audio and found no English copy, it's marked Leaving Soon and gets a Radarr import-list exclusion, so the list doesn't add it again. Films on a quality profile that allows other languages, and films someone watched or favourited, are left alone.

## 0.2.0rc116 (2026-11-09)

- **The hidden-accounts switch for picks says when it can't work.** With Curatarr set to leave hidden Jellyfin accounts out of its pages, or to ignore them completely (Settings → Integrations → Hidden Jellyfin accounts), they can't be listed or picked for. Ignored, Curatarr doesn't read what they watch either. The switch slid on and nothing happened. It's now greyed out with the reason and a link to that setting.

## 0.2.0rc115 (2026-11-09)

- **Hidden accounts appear as soon as their switch is on.** Sliding *Include accounts hidden from Jellyfin's sign-in screen* on now lists those accounts straight away, marked "(hidden)", to tick or untick in the same save. Before, they appeared only after saving.

## 0.2.0rc114 (2026-11-09)

- **Household choices is laid out like Enhance.** Each choice is a card that opens, with a line saying what it's set to and an On/Off chip that follows its switch, under two headings: what cleanup keeps, and what Curatarr puts in Jellyfin. Picks for each person groups its switches, the accounts it covers and this week's picks, each under its own label. The save bar says when something isn't saved yet.

## 0.2.0rc113 (2026-11-09)

- **Picks explain how they're chosen** under *Make picks for each person*, like the other settings: what a film is matched on, what counts for more, and how the list keeps some range and changes week to week.

## 0.2.0rc112 (2026-11-09)

- **Picks for hidden accounts are a choice.** rc111 always left out accounts hidden from Jellyfin's sign-in screen. *Include accounts hidden from Jellyfin's sign-in screen* (Settings → Household choices, off by default) lists them with the rest, each to tick or not.

## 0.2.0rc111 (2026-11-09)

- **Accounts hidden from Jellyfin's sign-in screen get no picks.** An admin account or a spare one isn't someone choosing a film to watch. Hidden accounts are no longer offered on the settings page, and any playlist made for one is removed.

## 0.2.0rc110 (2026-11-09)

- **Picks for each person** (Settings → Household choices, off by default). Each Jellyfin account gets a private playlist, "Picks for" its name, of ten unwatched films matched to what it has favourited and finished. Playlists show on every Jellyfin app, Roku included. Only films that account can see are picked: its libraries, within its parental rating. A film leaves the list a few minutes after it's watched, and the list is made again weekly, with films passed over making way for others. Accounts need five favourited or finished films first. The settings page shows each account's picks and what each is like.

## 0.2.0rc109 (2026-11-09)

- **The time left for chapter quality checks is honest.** It assumed a hundred files an hour for each library, the size of the batches queued. Most of those files need new chapters, a few minutes each, so the real pace was nearer forty an hour in all. The ones already queued were also counted twice, as chapter jobs and as quality checks. The estimate now follows how many were judged over the last day, and counts each file once. On one library it went from "11 h" to "2 days 8 h".

## 0.2.0rc108 (2026-11-09)

- **New episodes no longer wait behind files being looked at again.** With *Replace chapters that are no use* on, files kept with their own chapters are looked at again a hundred at a time. A hundred more were queued every hour however many were still waiting, and most need new chapters, which takes a few minutes each, so the queue grew by about seventy an hour. Being queued earlier, they also went before newly imported files, which could wait days for chapters, subtitles and skip markers. Now the queue is only topped up to a hundred, and new files go first.

## 0.2.0rc107 (2026-11-09)

- **Skip-marker re-checks move along while chapter work runs.** Episodes checked under older rules (credits, intros, recaps) were queued one at a time, and only when no other job was waiting, so a long chapter backlog held them all up. They have a job slot of their own, so a few are now kept queued for it all the time. What's up next still goes first.
- **Fingerprints cover only the first 45% of an episode**, where intros are, so making one takes about half as long. Fingerprints already made are kept. On the labelled episodes the intros found are the same.

## 0.2.0rc106 (2026-11-09)

- **An intro edge moves only when it moves a second or more.** rc105 widened Intro Skipper's intros by as little as half a second, which nobody notices when watching. It now leaves an edge alone unless it moves at least a second, as credits starts already do. Intros rc105 widened are put back and checked again.

## 0.2.0rc105 (2026-11-09)

- **Intro skips cover the whole intro.** Intro Skipper's intros usually start a few seconds late and end a few seconds early, so the opening titles' first and last moments still played. Curatarr now fingerprints each episode (one tiny picture a second and the sound, about 40 seconds an episode, made once) and finds the footage the season's episodes share. Each edge of Intro Skipper's intro moves out to where that footage starts or ends, snapped to the cut, by at most 10 seconds. On 28 episodes labelled by eye, Intro Skipper's intro was right at both ends on 1 of the 17 it found; widened, on 11. None now skips into the show. Episodes where Intro Skipper found no intro are left alone: there, shared footage alone was too often something else, such as a dark scene after the titles. Each change is listed on Enhance → Skip markers with Undo. Episodes checked before are checked again in the background, what's up next first.

## 0.2.0rc104 (2026-11-09)

- **A reading speed for Curatarr's subtitles** (Settings → Enhance → Subtitles, per library). **Standard** is as before. **Relaxed** brings each line in a little earlier and keeps it up longer, with time to read it at 14 characters a second. **Slow** goes further, at 11 characters a second. A line never runs into the next one, so fast talk changes little: on one episode, lines stayed up 2.6 seconds on average at Standard, 2.9 at Relaxed and 3.1 at Slow. Changing it re-times the files already made from their saved transcripts, ten at a time ahead of other subtitle work, without transcribing again.

## 0.2.0rc103 (2026-11-09)

- **"Previously on" recaps end where they really do.** A recap's end was the last line quoted from an earlier episode. Recaps often run on with a few wordless clips, so the skip stopped short, and a stock phrase heard in several episodes ("get away from me") could carry it on into the new episode. Now a line counts as a quote only when it's particular to an earlier episode (any season, not just the last three). After the last quoted line, the recap runs up to the intro when it starts within half a minute, or else to the longest fade to black in the next 25 seconds. On 20 recaps labelled by eye, 15 ends are now within 3 seconds, against 4 before, and only one is late (3.4 seconds). Recaps found before are checked again in the background, what's up next first.

## 0.2.0rc102 (2026-11-09)

- **The transcription model can follow the recommended one.** The settings page saved the model with everything else, so installs that never chose one were stuck on medium after rc101 made large-v3-turbo the default. The list now starts with **Recommended (turbo)**, which isn't saved as a fixed choice, so a better default reaches it later. An install whose saved model was medium switches to Recommended on upgrade, unless transcription is set to run on the processor, where medium is quicker.

## 0.2.0rc101 (2026-11-09)

- **Transcripts no longer drop lines, and the default model is large-v3-turbo.** Whisper ran behind a speech filter that drops anything it doesn't take for speech, and it also dropped lines said quietly or over music. Against the official subtitles of four episodes and a film, about one word in six was wrong, missing or extra, and most of those were missing. In one drama episode, 557 words were dropped. Now the filter is used only to tell which language is spoken. The whole track is then transcribed in that language, skipping silences long enough for Whisper to invent words in. With large-v3-turbo as well, the gap fell from 16% to 12% on average, and from 22% to 8% on the drama, and transcribing is faster than with medium. Most of what's left isn't a mistake: "you've" against "you have", the spelling of a name, an "uh" the subtitles leave out. Pick **turbo** under Settings → Enhance → Chapters to switch an existing install. Subtitle files Curatarr made the old way are made again in the background, what's up next first. Chapters already made stay as they are.

## 0.2.0rc100 (2026-11-08)

- **One chapter for nearly the whole file is replaced, whatever it's called.** Some downloads have "Chapter 01" for the whole episode and a one-second "Credits" at the end. Because "Credits" is a real name, the list was taken as one someone made, and kept. A file whose longest chapter runs nine-tenths of it or more now counts as having chapters that are no use. Files kept with their own chapters are looked at again, a few at a time.

## 0.2.0rc99 (2026-11-08)

- **A credits start is never moved more than half a second later.** rc98 could move Intro Skipper's start up to 2 seconds later, to a fade, and on one episode the fade was between two credit cards, so the credits were already showing. Starts now move back to the break before them, or forward at most half a second. That scores the same on the labelled episodes. Episodes rc98 already changed are put back and placed again.

## 0.2.0rc98 (2026-11-08)

- **End credits start where the picture does.** Intro Skipper finds credits by their music, usually starting them a few seconds late, and misses credits whose music changes every week. Curatarr now reads the last six minutes of the picture for credit lettering and moves a start back to the fade to black or hard cut that leads into it. It uses the earlier of Intro Skipper's start and the lettering's, replacing Intro Skipper's marker or adding one where it had none. On episodes labelled by eye, 26 of 33 starts were within 3 seconds (Intro Skipper: 9), and 11 of 16 episodes the rules weren't tuned on (Intro Skipper: 4). None started early, which would skip the end of the show. Short end cards with no lettering are left as they were. Episodes checked before are checked again in the background, what's up next first, one at a time otherwise. Each change is listed on Enhance → Skip markers with Undo. numpy is now listed with the transcription extras (faster-whisper already needed it).

## 0.2.0rc97 (2026-11-08)

- **Review keeps Leaving Soon titles apart from what needs a decision.** They were listed with everything else and counted as candidates, so the page looked like a to-do list while Overview said nothing needed you. They're already decided, going on their date unless someone plays them, so they now sit under their own heading below. The count at the top is only what's left to decide.

## 0.2.0rc96 (2026-11-08)

- **A deletion is no longer stuck when the show has since left Sonarr.** When Sonarr answered a deletion too slowly to be sure it worked, Curatarr checked again each cycle by asking Sonarr for the show's files. If the show had been removed from Sonarr in the meantime, it kept asking about a show Sonarr no longer had, a bad request every 20 seconds, and the deletion never finished. A show or film no longer in Sonarr or Radarr now counts as deleted.

## 0.2.0rc95 (2026-11-08)

- **Generated subtitles are timed from each word.** Lines were spread over Whisper's segments, which often take in the silence around what's said, and a long segment showed the same line again in seven-second pieces. Lines could appear seconds before anyone spoke and stay long after. Now each starts just before its first word and ends a moment after its last, with time to read it. Against a Blu-ray's own subtitles for one episode, no line now appears more than 0.7 seconds early. The old file had 50 lines more than 2 seconds early and 45 more than 2 seconds late.
- **Each subtitle file records how it was made**: the transcriber, its model and how lines were timed, shown on the file's page. Files made an older way, or with another Whisper model than the one now set, are made again. What someone is watching or will watch next goes first; the rest go one at a time while nothing else is waiting. Transcripts now keep each word's time; one saved before is made again when subtitles need it.

## 0.2.0rc94 (2026-11-08)

- **Numbered chapters at real breaks are named from the transcript.** A disc's "Chapter 1", "Chapter 2"… at the story's breaks were kept as they were, since only machine-placed numbered chapters were replaced. With Smart Chapters on, they now keep their breaks and each is named from what's said in it, one short language-model request per chapter. A file with no speech keeps its numbers, and the originals are kept, so removing Curatarr's chapters puts them back. Files kept with their own chapters are looked at once more, a few at a time.

## 0.2.0rc93 (2026-11-06)

- **Chapters named with their start time are recognised as no use.** Names like "part 01 (00:07)" or "Chapter 3 - 0:21" didn't count as generic, so a film with a chapter every 7 minutes kept them. They now count, and files kept with their own chapters are looked at once more, a few at a time.

## 0.2.0rc92 (2026-11-06)

- **A wrong-episode mix-up that comes back is no longer fixed in circles.** Moving a misnumbered file away blocklists its release and searches for the episode it was filed under, but another copy of the same misnumbered release could come straight back, and be moved again (Top Gear went round twice in 40 minutes). rc90's once-a-week limit now covers every fix, not only downloading again. When the same mix-up returns within a week, the card says so and waits for a person. Fixing it then unmonitors the episode instead of searching again, and **Remove it** is offered too.
- **A card Sonarr changed under is looked at again.** The button said only "The episodes changed in Sonarr since this was found". It now reads Sonarr afresh, so the list shows what's there now, and says nothing was done.

## 0.2.0rc91 (2026-11-06)

- **New pictures to review show on Overview.** Posters and backdrops Curatarr made and waiting for approval were only counted on the Posters pages. Overview's *Needs you* now lists them too, linking to Review.

## 0.2.0rc90 (2026-11-06)

- **Downloading a wrong episode again no longer goes round in circles.** Once a release is blocklisted, Sonarr searches by itself. A release group that numbers a season its own way sends the same mix-up straight back, so the automatic fix downloaded it again and again. An episode is now downloaded again automatically at most once a week. If the new copy is the wrong episode too, the card says so and waits for a person.
- **Remove it**, on the same cards: blocklist the release, delete the file and unmonitor the episode, for an episode whose releases are all numbered that way.

## 0.2.0rc89 (2026-11-06)

- **Overview's buttons work in place too**, like Problems: Keep, Replace, Search, the wrong-episode buttons and the rest send in the background and redraw the page where you are. Reconcile now and Discover still load the page afresh, so their progress line follows the job. A message from an action that went to another page now shows too.

## 0.2.0rc88 (2026-11-06)

- **Enhance → Problems works in place.** Every button on the page is sent in the background. Only that button shows it's working, and the page is redrawn where you are, keeping your scroll position and open sections. Several things can be clicked one after another without waiting for the page to reload. What happened comes up as a note in the corner, and the page's badge updates. If the background request fails, the click is sent the usual way.

## 0.2.0rc87 (2026-11-06)

- **Every wrong-episode card offers a fix.** When a download's name was close to several episodes, there was nowhere to move the file, so the card offered only *It's right*. Such cards now offer **Download it again**: blocklist the release, delete the file and search for the episode it's filed under. With the automatic fix for misfiled episodes on, Curatarr does this itself when what's said in the file clearly fits another episode. When it fits none of them, the card says it may be another show with the same name, and leaves it to a person.

## 0.2.0rc86 (2026-11-06)

- **Downloads that can't be imported can be retried automatically** (Settings → Automatic, off by default). The worker looks at Sonarr's and Radarr's queues every ten minutes. With this on, it blocklists a download that finished but can't be imported, removes its files and searches for another release, with the same checks as the button on Problems. The same episode or film is retried at most twice a week, then left on Problems for a person. These downloads now count towards the Problems badge.
- **English audio's "changed" count comes from History.** A file's own record is replaced when it's looked at again, after its TV-friendly copy is added for example, so the count read low.
- **Acquisition and Retention no longer repeat the settings navigation**, like Household.

## 0.2.0rc85 (2026-11-05)

- **Enhance's coverage figures line up on the right.** Where a bar's name was too long to share a line with its count, the count and percentage moved under it on the left, so the percentages no longer lined up down the page. They now stay on the right either way.

## 0.2.0rc84 (2026-11-05)

- **One clip in another language no longer stops English going first.** Curatarr listens to a few short clips of a track before trusting its English tag. One clip in another language was enough to leave the track second: a theme song in Japanese, a scene spoken in Portuguese, or a line misheard as Welsh. Once three clips are clearly English, one in another language is now allowed. Tracks turned down before are heard again once.

## 0.2.0rc83 (2026-11-05)

- **A dub that runs past the film no longer stops its removal.** A file is as long as its longest track, often a foreign dub that runs a few seconds (in one case 95 seconds) past the film, so after removing it the copy looked cut short and was refused, leaving the other language first. The check now compares how long the picture runs. Copies refused that way, for English first and for subtitle tracks in other languages, are made again once.
- **No more repeated poster warnings for removed titles.** When a title that had a *Leaving soon* poster was removed, Curatarr kept trying to put its original poster back every cycle, logging a warning each time. A poster whose title Jellyfin no longer has is now let go. One whose title is still there but is missing just that picture is tried again as before.

## 0.2.0rc82 (2026-11-05)

- **The progress bars count everything Curatarr is working through.** Chapter quality checks, English audio and subtitle tracks in other languages now count towards the overall bar. Each has its own bar on Enhance → Progress and Overview's Library care. Overview's Playable audio, Seeking on Roku and Subtitle tracks bars are back, alongside the three main measures.

## 0.2.0rc81 (2026-11-04)

- **Audio in other languages can be removed** (Settings → Enhance → Playable audio, off by default). With Play English first on, once Curatarr has heard a file's English track, audio tracks tagged as other languages are removed, including from files where English already leads. Only downloading the file again brings them back. English and untagged tracks stay, files with no English track aren't touched, nothing is re-encoded, and History lists what went.

## 0.2.0rc80 (2026-11-04)

- **English plays first means the first track.** Jellyfin's Roku app direct-plays a file's first audio track whatever the default flag or the track picked says, so rc79's change of flag wasn't enough. A file with another language ahead of a track heard to be English is now copied with English first and default, nothing re-encoded, checked, and moved over the original, including files where English was already the default. One or two at a time, never one that's playing. Files are looked at again once. Audio track numbers change in those files, so someone's saved track choice for one may point at another track.

## 0.2.0rc79 (2026-11-04)

- **English plays first when a file has it** (Settings → Enhance, on by default). Curatarr only corrected a commentary or audio description set as the default, and only films had their languages checked, so an episode whose release made Japanese or Turkish the default played that on players that follow the file, even with Jellyfin set to prefer English. When the default track is tagged as another language and another track is tagged English, Curatarr now listens to the English track and, once it hears English, makes it the default in place. Files already checked are looked at again once. Nothing is re-encoded, and the other languages stay. It follows Settings → Automatic, or asks on Problems. Curatarr's chapters and subtitles made from the old default are redone, and the TV-friendly AC3 copy is made from the English track, so it no longer has to be converted during playback.
- **Completed downloads that cannot import can be retried from Problems.** Curatarr groups a stuck season pack into one item. Blocklist and try another removes the download and its files through Sonarr or Radarr, blocklists that release, and searches for the missing episodes or film. It checks the live queue, library files and dry-run policy again before acting, and says when a search may find no acceptable source. It asks first, works in place without reloading the page, and is recorded in History, including when the search couldn't start. A download whose episode or film already has a file gets a note instead of the button, and the page doesn't wait long on a Sonarr or Radarr that isn't answering.
- **The main pages put decisions first.** Overview's library-care card no longer stretches beside a long list of things needing attention, and shows its three main coverage measures; the rest remain on Enhance. A title now states its cleanup status before its controls. Household settings no longer repeat the settings navigation.

## 0.2.0rc78 (2026-11-01)

- **Settings → Enhance: a card's On/Off follows its switch.** Turning an option on inside a card left the card saying *Off* until the page was saved, which read as if the switch hadn't worked. The chip now changes as the switch does, and the save bar says *Not saved yet* until Save is pressed.

## 0.2.0rc77 (2026-11-01)

- **Replace chapters that are no use** (Settings → Enhance → Chapters, off by default, per library). Some releases carry chapters that don't help anyone find their place: fifty-odd numbered "Chapitre 01…52" a minute apart, one every five minutes wherever it falls, or a single chapter for the whole file. With this on, a file's own chapters are kept unless every one is just numbered and they're also that dense, timer-placed or alone; then Curatarr makes its own. Numbered chapters at real story breaks (a disc's) and any with real names stay. Files already kept with their own chapters are looked at again once, a hundred at a time, and the originals of any replaced are kept, so removing Curatarr's chapters restores them.

## 0.2.0rc76 (2026-11-01)

- **Subtitle tracks in other languages are removed** (Settings → Enhance → Subtitle tracks, off by default). Releases often carry a dozen subtitle tracks, and a player choosing subtitles by itself can pick the wrong one. Each MKV file is looked at once, and the tracks not in a kept language (English unless you list others) are removed: a copy without them, checked, then moved over the original, so nothing is re-encoded and video, audio and chapters stay. An untagged track stays only when its name says a kept language. One or two files per worker cycle, never one that's playing, what's about to be watched first; Enhance and Overview show the progress, and History what was removed. This does what a transcoder such as Tdarr is often kept for: on a library of about 9,000 files it decided the same as a Tdarr "English subtitles only" plugin for every file checked.

## 0.2.0rc75 (2026-11-01)

- **Fixed: misfiled-episode evidence outlived the file it was about.** The subtitle check's finding that a file is another episode is kept with the file's name, and a file moved into that slot afterwards (fixing the mix-up) takes the same name, so the old finding stayed listed. The size of the file is now kept with new findings, and any finding is dropped once what's said in the file clearly fits the episode it's filed as.

## 0.2.0rc74 (2026-11-01)

- **A run of misfiled episodes is fixed as a run.** A release numbered from another starting point (a pilot counted into the season, a special left out) files every episode the same number of slots off. Episode summaries are often too alike to settle any one of them clearly, so each was left for a person. Now three or more files in a row, each named for the episode that many slots away and each leaning towards it (none fitting where it's filed), confirm the whole run, and the pilot at its head if its own slot is empty; the automatic fix then moves them one at a time. Seen on a classic series whose release counted the feature-length pilot as episode 1.
- **Fixed: subtitles that followed a mislabelled file were taken as proof.** Subtitles are downloaded for a file's release, so a release numbered one episode off gets subtitles numbered the same way: they agree with the file, and the subtitle evidence then pointed one episode off in the *other* direction. A whole season of a reality series was flagged one episode late when every file was one episode early (each episode is named for where it's filmed, which settled it). Subtitle evidence is now set aside when what's said in the file clearly fits a third episode's summary.

## 0.2.0rc73 (2026-11-01)

- **Misfiled episodes for other tools.** `GET /api/v1/problems/misfiled` (read with the API key from Settings, like history) lists the episodes Sonarr seems to have filed under the wrong episode that need a person, with the evidence and a link to Enhance → Problems. Ones Curatarr fixes by itself, ones waiting for their slot to be freed, and dismissed ones aren't listed, the same as on the home page. A dashboard can show it instead of running its own, less careful check.

## 0.2.0rc72 (2026-11-01)

- **A picture the image service's safety system refuses is tried once as an original take.** ChatGPT's safety system sometimes turns a picture down, usually a trademarked character (a superhero's costume and emblem) with real people's faces in it. Asked the same way it was refused again, using up every try. Curatarr now recognises the refusal and asks once more for something genuinely different: a new scene, without the title's own art, designed afresh, with a note asking for no trademarked character, costume, emblem or logo. The rest of the set follows. If that's turned down too, it stops at once and says so (a local engine, or the title's own art, is left to you). Such pictures are marked *Original take, after a safety refusal* on the job and in Review, and the note can be changed on the Looks page.

## 0.2.0rc71 (2026-11-01)

- **The default look, instead of a locked house look.** Posters → Looks now has a **default look**, which Generate and Batches start from every time (they no longer carry over whatever was typed last, which is how a one-off "going for funny" crept into later runs). Nothing's locked: change the settings for a run as you like, and **Restore the default** puts them back in one click. The default look is edited on the Looks page; each earlier one is kept there with **Put this one back**, and **Restore the built-in look** puts Curatarr's own words back while keeping your reference photos, cast and engine. Saved looks by name are still there to **Try it** and **Make it the default**. A link that sends no settings (such as one that only picks the titles of a batch) gets the default look.
- **The built-in look** is "An extreme, heightened take on the story, like an over-the-top movie poster…" again: starting from each film's own art, it made the pictures a test run liked best. A look left on the built-in one follows it.

## 0.2.0rc70 (2026-11-01)

- **Saved looks, tried out before they're locked in.** Posters → Looks (it was House look) keeps any number of named looks, each with its own look, reference photos, cast, engine and options. **Try it** on a look's card opens Generate with that look chosen: pick a few titles, and the pictures wait in Review as usual. The card lists the titles it's been tried on. When one works, **Make it the house look** (with *I'm sure* ticked) locks it in; the house look is a copy, so changing the saved look later doesn't change it. Generate and Batches offer the house look, every saved look by name, or other settings for that run; a saved look is read-only there too. Looks can be changed or deleted from their cards; deleting asks first.

## 0.2.0rc69 (2026-11-01)

- **The house look: artwork settings that are known to work, locked in.** Posters → House look keeps one set of settings: the look, the reference-photo folder, who's in the pictures, the engine, whether to start from the film's own art, and the two reference options. Generate and Batches start from it and show it read-only; while it's chosen, nothing else the form or a link sends is used, so it can't be blanked or changed by accident. To change it, edit it on its own page and tick the box to confirm. Every earlier version is listed there with **Put this one back**, and both work in place, without reloading the page. Choose *Other settings, for this run only* to try something different without touching it.
- **Extra for these titles.** Generate and Batches have a box for a wish that's only for this run ("In this case we are going for funny."). It's added after the look for those titles and never kept, so it can't creep into the next batch.

## 0.2.0rc68 (2026-10-31)

- **Fixed: a link to Posters → Batches blanked the saved look and reference photos.** The batch page remembers what you chose, and opening it from a link that picked only the titles saved an empty look, no reference-photo folder and the default engine over your own. Such a link now keeps them.

## 0.2.0rc67 (2026-10-31)

- **Fixed: a film deleted in Jellyfin stayed listed, and deleting it again failed.** With the Curatarr plugin, Delete in Jellyfin's web app deletes the title through Radarr or Sonarr. Radarr removed the files, but nothing told Jellyfin, so the title stayed in the library until Jellyfin's next scan; deleting it again there was refused ("Radarr doesn't have a file") and Jellyfin showed *There was an error deleting the item*. Curatarr now tells Jellyfin the files are gone after every delete it makes, as Radarr's and Sonarr's own Jellyfin connection would, so the title drops out within seconds. Deleting a title that's already gone is no longer an error: Curatarr tells Jellyfin again.

## 0.2.0rc66 (2026-10-31)

- The same as 0.2.0rc65 (tagged by mistake before these changes were committed).

## 0.2.0rc65 (2026-10-31)

- **Fixed: recaps checked too early were never marked.** A recap's end is found by matching its clips with the earlier episodes' transcripts; an episode checked before those were transcribed got no recap marked, and so no *Skip Recap*, even though it plainly opens with "Previously on…". Such an episode is now recorded as unclear and checked again once more of the earlier episodes have a transcript, and its page says so. Episodes checked before this that open with a recap are checked again, once, in the background (59 in one library).

## 0.2.0rc64 (2026-10-31)

- **Logos aren't made from a film's own art any more.** Made that way, a logo comes back almost unchanged: there's no one in it to recast. Jobs starting from the film's own art leave logos out (they're still made for *a new scene from the story*), and the Posters page has **Use the original logos**, which asks first and then puts every title back on its own logo, for every account, and cancels the logos not made yet. The generated logos are kept, so any can be put on again from a title's page.
- **Remake the pictures from the old prompts.** Posters → Batches has a new choice of titles, *Remake pictures from the old prompts (oldest first)*: titles whose generated pictures came before Curatarr made them from each film's own art, oldest first, for the accounts ticked. Titles already remade, or being remade, are left out. Each new picture waits in Review beside the one it would replace.

## 0.2.0rc63 (2026-10-31)

- The same as 0.2.0rc62 (tagged by mistake before these changes were committed).

## 0.2.0rc62 (2026-10-31)

- **Cancel jobs from Posters → Jobs.** Each job that's waiting or being made has its own **Cancel** in its row, and **Cancel all waiting** (it asks first) stops every unfinished job at once, on every page. Pictures already waiting for review stay. Both work in place: the rows and the counts at the top update without reloading the page. Before, a job could only be cancelled from its own page, one at a time.

- For contributors: the pre-commit hook (`git config core.hooksPath scripts/git-hooks`) also runs ruff, the formatter check and the whole test suite, and refuses the commit if any fails, or if changes are unstaged or new files unadded (the tests would then run on something other than what's committed). AGENTS.md now asks for the GitHub Tests run to be checked after every push.

## 0.2.0rc61 (2026-10-31)

- **Subtitles show when an episode file is really another episode.** When an episode's own downloaded subtitles don't match what's said in it, the subtitle check compares its speech with the rest of the season's subtitles. A file whose speech is in another episode's subtitles (most of its lines, and far more than in any other's) is that episode, whatever its name says. A season of a popular show had half a dozen of these: Blu-ray releases numbered the end of the season differently, so one episode was there twice, another was missing, and a few sat one slot off. The misfiled-episode fix (Enhance → Problems, or Settings → Automatic) now acts on this evidence too, not only on a download named for another episode. When the other slot's file matches its own subtitles, the misfiled one is a second copy: it's deleted, the download that brought it is blocklisted, and the episode is searched for again. Otherwise it's listed for you to decide. Subtitles set aside before this are checked again once.

- For contributors: checks that keep personal data out of this public repository. A test fails on home folders, private network addresses, real email addresses and AI session links in any tracked file or commit message, and optional commit hooks (`git config core.hooksPath scripts/git-hooks`) refuse commits containing words from your own private list. See AGENTS.md and docs/DEVELOPMENT.md.

## 0.2.0rc60 (2026-10-30)

- **The default look for made pictures starts from the original artwork.** It read "An extreme, heightened take on the story…", from when pictures were made from the plot. It's now a heightened take on the original artwork: its composition, mood and palette pushed further, with big, intense expressions and dramatic lighting. A look still saved as the old default (it's saved with the form) follows the new one; a look you wrote yourself is left as it is.

## 0.2.0rc59 (2026-10-30)

- **Subtitle files with no language in their name are judged by their words.** A file named just `<video>.srt` used to count as English. Now it counts only if it reads as English: in English subtitles the commonest small words ("the", "you", "and"…) make up a third or more of all words, and in other languages a few in a hundred. A film whose only subtitles are an untagged foreign file now gets English ones, and the sync check no longer sets such files aside as "not this film's words". Files set aside that way are put back. Files too short to tell count as before.
- **Subtitles saved as UTF-16** (a zero byte beside each letter) are now read properly, by the sync check too, and written back the same way. They were read as gibberish, so they were never really checked.

## 0.2.0rc58 (2026-10-30)

- **Fixed: subtitle times with a leading zero in the milliseconds were misread.** `00:00:46,083` was read as 46.830 s, so about one time in ten was up to 0.9 s off: in subtitles Curatarr re-timed (a line could end late or start early) and, slightly, in the sync check. Times are now read exactly. Subtitles Curatarr re-timed before this, and nobody has changed since, are re-timed again from their kept originals.

## 0.2.0rc57 (2026-10-30)

- **Fixed: a few stray matches could get good subtitles set aside.** Each stretch listened to was measured by the middle of all its matched lines, so in a quiet stretch two chance matches far away (with only two real ones) made subtitles that were in sync look 15 seconds out (Beetlejuice Beetlejuice). A stretch is now measured by its largest group of lines that agree with each other; a real cut, where most lines agree on a new offset, still shows. Files set aside before this are put back and checked again once more.
- Re-timed subtitles keep their name (`….en.srt`), so Bazarr still counts them as English and doesn't download them again; Bazarr only recognises names that end in the language.

## 0.2.0rc56 (2026-10-30)

- **Fixed: subtitles only a little uneven were set aside.** Subtitles within a couple of seconds everywhere, but not by a single steady amount, were counted as unfixable, set aside and replaced (about half of those set aside so far, Moana among them). Subtitles are now set aside only when they're more than 3 seconds out somewhere; closer ones are left as they are ("close enough"). Files set aside before this are put back on their own and checked again, and Curatarr's own subtitles for them are removed if unchanged (they're made again from the saved transcript if the check still says so).
- **Fixed: re-timing failed with "Operation not permitted"** on network shares where Curatarr can't copy a file's dates. The original is now copied by its contents only. Those files are tried again.
- **Fixed: one stretch heard as another language stopped the check** (a Scottish or Northern English accent heard as Welsh, a scene in French). Most of the stretches listened to must be another language before a film counts as not English; files skipped that way are tried again.

## 0.2.0rc55 (2026-10-30)

- **Enhance → Subtitles**, a new tab, shows what happened: how many subtitle files were checked, in sync, re-timed, set aside or couldn't be told, how far through the library the background check is, and each re-timed or set-aside file with what was wrong. Buttons work in place: **Undo** a re-timing, **Bring back** a file set aside, **Check again**, **Check all again**, *Make subtitles for N without*, and **Make Curatarr's own for every file** (asks first; any English ones are kept beside them). What you undo or bring back stays that way until the file changes. Progress counts subtitles re-timed.

## 0.2.0rc54 (2026-10-30)

- **Out-of-sync subtitles are fixed.** Downloaded English subtitles are often timed for another release of the same film: a different opening shifts every line, and a different frame rate (24 against 23.976, 25 against 24) makes them drift further out as it goes on. Curatarr used to see "already has English subtitles" and leave such files alone. Now a subtitle job listens to four short stretches of the film (about ten minutes in all) and matches what's said to the subtitle lines. Subtitles off by a steady delay or drift are re-timed to the speech, with the original kept beside them as `.unsynced`. Ones that can't be fixed that way (another cut of the film, or another film) are set aside as `.out-of-sync`, and Curatarr makes its own. Removing Curatarr's puts them back. Too little speech to tell, or audio that isn't English, leaves the file as it is. Only SRT files are checked, and each is checked again only if it changes. Subtitles the library already had are checked in the background, a few at a time. On by default: Settings → Enhance → Subtitles, *Fix English subtitles that are out of sync*.

## 0.2.0rc53 (2026-10-30)

- **Pictures made with ChatGPT start from the film's own artwork, not its plot.** The prompt gave the plot as the picture's "key imagery", and the model illustrated it (John Wick's dog turned up on his poster), while the original art was only a "tonal reference". Now, by default, each picture is a new version of the title's own picture of that type (its poster, background, logo…, from Jellyfin), keeping what makes it recognisable (concept, composition, mood, palette, era, iconic imagery, lettering), with your cast in place of the actors, each in the costume of the character they replace, and nothing added that the artwork doesn't have. The plot isn't sent. **Start from** (Generate, Batches, and the Posters page for *Make them with ChatGPT*) can choose *A new scene from the story* instead, and titles without original art always get one; then the story gives only mood and setting, never plot details to draw.

## 0.2.0rc52 (2026-10-30)

- **Review without reloading the page.** Approve, Turn down and Make it again (and a job's Approve the whole set, Cancel, Retry and engine change) now work in place: a short note confirms what happened, and the page doesn't reload. On Review, a picture you've dealt with folds to a one-line note and the next moves up, so going through many is quick; on a job's page, just that picture is redrawn. If the background request fails, the button works the usual way.

## 0.2.0rc51 (2026-10-30)

- **Fixed: Overview reloaded the whole page every 15 seconds during a reconciliation**, closing anything you'd opened and jumping back to the top. Only its status line updates now, in place; when the run finishes, the line says so with a link to show the new numbers.
- Enhance's activity card is only redrawn when something in it changed, and keeps your place on the page. No page in Curatarr reloads itself any more (a test now checks every page).

## 0.2.0rc50 (2026-10-30)

- **Fixed: job pages closed whatever you'd opened every few seconds.** While pictures were being made, Jobs and a job's page reloaded their contents every five seconds, closing any section you'd opened and undoing ticks. They now ask Curatarr what changed and update only that, without reloading: progress bars move in place, and a picture or a job's row is redrawn on its own only when it changes (a new picture, a new state), keeping what was open, ticked or typed in it.
- **"Put on for" starts from who has the picture now.** When a title already has a custom picture of that type, the new one starts ticked for exactly the same people (the accounts that have one, and everyone only if there's one for everyone), so replacing it changes nothing about who sees what unless you choose to. Without one, it's whom the job was made for.

## 0.2.0rc49 (2026-10-30)

- **Fixed: "Use each title's original art" usually sent nothing.** Curatarr looked for the art only beside the title's file, and most libraries keep it in Jellyfin's own metadata folder, so the AI got no original poster or logo to take the feel and lettering from. It now asks Jellyfin when the art isn't beside the file: the picture from before any custom one for everyone, or Jellyfin's own where only some accounts have their own (never your own art passed off as the original). Codex is given the title's original poster, logo and picture of the type it's making; a local model the logo, for the lettering.
- **Review is quicker to work through.** Each picture sits large beside the versions people see now, with **Put on for**, **Approve and put on**, **Turn down** and **Make it again** right under them. What it was given (folded, with a one-line summary such as "4 photos of Alex, 4 photos of Sam, the set's poster, 3 pieces of original art", or a note when no original art was found) and how it was made are folded away until you open them. Every picture opens full screen, references and Jellyfin's own included.

## 0.2.0rc48 (2026-10-30)

- **Review shows every version in use, and you choose who gets the new one.** Each picture under Review (and on its job's page) now sits beside every version of it people see now, captioned with who sees each (Jellyfin's own for everyone else, and each account's own, accounts with the same picture together), instead of only one. **Put on for** ticks choose who gets the new one, everyone and/or any accounts, starting from whom the job was made for; *Approve the whole set* has the same ticks. Putting a new version on for some accounts leaves the version others see as it is.

## 0.2.0rc47 (2026-10-30)

- **Generate, Batches and Benchmarks remember your choices.** Each form starts from what you chose last time, kept for you on the server (so on every device): the picture types, who they're for, the engine and worker, the photos and who's in them, the look, and the box allowing the photos to go to an outside service, so it's ticked once and stays ticked.

## 0.2.0rc46 (2026-10-30)

- **See each picture as soon as it's made.** Posters → Jobs shows a small preview of every finished picture beside its job, as it arrives (the page updates itself while anything's being made); click one to review it on the job's page.
- A set's other pictures say plainly that they're waiting for the new poster the job is making, which they're made to match.

## 0.2.0rc45 (2026-10-30)

- **Fixed: a job could wait forever without saying why.** With only Codex on offer, a job left at *Best available* sat at "Waiting", even with its photos allowed to go out. Best available now uses an outside service when the job allows it and nothing on your own computers can make it, and Generate chooses Codex when it's the only engine.
- **Every waiting picture says why** on Jobs and its job's page (no worker online, the engine not ready, a usage limit until a time, the set's poster first, Curatarr paused, a paused batch…), and a waiting job's engine can be changed on its page.
- **Fixed: a worker asking for work while Curatarr was busy got a server error** ("database is locked"). It's now told to come back shortly, and a worker marks itself seen at most once a minute instead of at every request.

## 0.2.0rc44 (2026-10-29)

- **Setting up a worker is one paste.** Adding a worker on Posters → Workers now shows a single command, with its token in it, that connects the worker, finds Codex and ComfyUI, and starts it in the background as a user service (now and at every sign-in). The service follows the installer's current release, so it's upgraded with Curatarr.

## 0.2.0rc43 (2026-10-29)

- **Fixed: a worker run as a service couldn't find Codex.** Services don't get a terminal's PATH (Codex usually lives in `~/.local/bin`), so the worker reported Codex as not installed. `curatarr-artwork-worker setup` now saves Codex's full path.

## 0.2.0rc42 (2026-10-29)

- **Make them with ChatGPT, without copying prompts.** Posters → Artwork has a **Make them with ChatGPT** button beside the prompt writer: your worker sends each picture to ChatGPT's image tool through Codex, signed in on its computer, with the prompt options as saved, and each waits for you under Review. Tested end to end with a household's own photos. When the plan's image allowance runs out, the rest wait for it to reset.
- **Codex isn't asked again by itself.** Text recognition can't read thin, spaced-out lettering, and each retry used the plan's allowance; ChatGPT's pictures now take one try each (the checks still show in review). Local models still try again when a title's misspelled.

## 0.2.0rc41 (2026-10-29)

- **Qwen-Image-Edit, a better local engine for pictures of you.** Tested on a household's own photos and favourite films, FLUX.2 Klein lost people's likenesses and each film's look; Qwen-Image-Edit 2511 (a free download, docs/ARTWORK.md) kept them far better and dresses the cast as the film's own characters. When it's installed, it's used for pictures with people.
- **Reference photos are used more carefully**: each is cropped to the head (whole photos had their clothes, sunglasses and T-shirt slogans copied onto the posters), and each person's most typical photos are the ones used, so a photo in sunglasses or heavy make-up isn't. Curatarr now sends a worker all of a person's photos (up to five) to choose from. Prompts ask for the story's own characters, in their costumes.

## 0.2.0rc40 (2026-10-29)

- **Compare generated pictures with the ones you have** (Posters → Compare). A title's picture as it is now (made with ChatGPT, say) and one a local model made for it, side by side in random order: choose the better with ← and →, and see which was which after. Your choices are tallied by picture type and engine, and the new ones you preferred are listed, to put on from their job's page.
- **Make local alternatives**: a batch can now make new pictures for titles that *have* them (newest sets first), to compare, without replacing anything. The Posters page's AI section can also hand its prompt options straight to your workers (**Generate these locally**, **Make local alternatives to compare**) instead of writing prompts to copy.
- **Better likeness from reference photos where the face is small**: the worker crops such photos to head and shoulders before the model sees them. Banners are now made by Krea 2 by default (FLUX.2 kept putting people in them).

## 0.2.0rc39 (2026-10-28)

- **Generate artwork with AI, from Curatarr itself** (Library → Posters → Generate). Choose titles and picture types, and a **worker** makes them: a program on this computer or another (it only connects to Curatarr, with its own token, so it needs no open port or shared folders), running a local image model through ComfyUI (FLUX.2 Klein, Krea 2, SDXL with IP-Adapter FaceID) or Codex's image tool with the computer's own ChatGPT login. Reference photos cast your household as the leads, a set's other pictures are made to match its poster, logos come out truly transparent, and each title is read back and made again when it's misspelled. **Nothing changes in Jellyfin until you approve a picture**, which then goes on like an imported one (original kept). Pictures can be approved one by one or as a set, made again with notes on what to change, or turned down. **Batches** make a library's missing artwork a few titles at a time, with a preview first, pause, resume and retry; **Benchmarks** compare engines on the same made-up films, with measured checks, your scores and blind A/B choices. Reference photos only go to an outside service (Codex) when you allow it. Setup: docs/ARTWORK.md. The copy-and-paste prompts still work as before.

## 0.2.0rc38 (2026-10-28)

- **Sort the Posters page and the Gallery.** Newest first (as before), oldest first, or by title A–Z or Z–A. Each person's choice is remembered, is shared by both pages, and sets the order the Gallery's title pages step through.

## 0.2.0rc37 (2026-10-27)

- **Fixed: the installed app reported the wrong version.** The published v0.2.0rc36 tag still packaged v0.2.0rc34, and the install instructions named that older tag. This release gives the package and install commands the same version.

## 0.2.0rc36 (2026-10-27)

- **Enhance says when it's waiting for Jellyfin.** While Jellyfin remakes the scrubbing thumbnails of files Curatarr rebuilt, the next rebuilds wait, and the activity panel said "Idle: nothing is queued" beside hours of work left, as if nothing were happening. It now says it's waiting for Jellyfin, for how many files.

- **Fixed: an out-of-range Library title page said no titles had been discovered**, and a very large page number caused a server error. Browse titles now shows the last available page.

## 0.2.0rc34 (2026-10-27)

Found by end-to-end testing: every page and form, odd input to every route, a copy of a real library, and a week of a live installation's logs.

- **Fixed: some shows' title pages failed to open** ("Internal Server Error"). Jellyfin lists a few episodes without a season or episode number, and sorting them beside numbered ones broke the page; the same could break the hourly always-keep fill, Leave after watched and a few labels. They now sort first and show as "S?E05".
- **Fixed: background jobs often failed with "database is locked"**, and a Jellyfin webhook could be lost. The hourly reconciliation kept one transaction open for the whole library (minutes, while Sonarr was asked about every show), and refreshing a title in Jellyfin after a file change held SQLite's write lock for the whole call; other writers gave up after 30 seconds. Each title is now saved as it's read, and changes are saved before Jellyfin is called.
- **Fixed: Enhance's live activity could fail** while a subtitle check was being saved.
- **Faster Enhance and Problems pages** (about 3.5 s to 1 s on an 8,000-file library): the lists of files waiting for Fix were read file by file.
- **A clear message when the secret key doesn't match**: a database used with a different `CURATARR_SECRET_KEY` (a restored backup, a changed config) made every page fail; it now says what's wrong and how to put it right.
- **Fixed: demo mode** failed on Search once and when writing picture prompts, and anything else the demo doesn't pretend to do now answers as an unreachable server would.

## 0.2.0rc33 (2026-10-26)

- **Each title has its own page in the Gallery**: its background fills the top of the page with its logo over it, then its poster, wide tile and banner, large, each opening full screen. ‹ › (or the arrow keys) step to the titles before and after it, **Slideshow** plays its pictures, and *Next* at the bottom leads on. A title's card on **Sets** opens it.

## 0.2.0rc32 (2026-10-26)

- **Posters → Gallery**: every title's custom pictures laid out to show people. **Sets** shows each title as a hero card (its background, with its poster and logo over it); **Backgrounds**, **Posters** and **Wide tiles** show every picture of that type on its own. Any picture opens full screen, with the arrow keys, swiping or the buttons to look through the rest, and **Slideshow** plays them by themselves.

## 0.2.0rc31 (2026-10-26)

- **Fixed: Household choices and Automatic were missing from More**, so on a phone they could only be reached through other settings pages' tabs.

## 0.2.0rc30 (2026-10-26)

- **Find Favorites moved to Settings → Automatic**, with the other things Curatarr does by itself (off by default). Off, the films are listed on Library → Collections to add by hand. A choice made on Household choices in 0.2.0rc29 is carried over.

## 0.2.0rc29 (2026-10-26)

- **Find Favorites** (off by default; in Settings → Automatic from 0.2.0rc30). When anyone favourites a film that's part of a series (a TMDB collection in Radarr), Curatarr adds the series' other released films to Radarr with the favourite's quality profile and folder, and searches for them, a few each hour. Films excluded in Radarr, hidden on the film series page, or added once before are left out; History says which favourite brought each one in.
- **Changed: a new installation starts with every automatic fix off.** The checks still run, and what they find waits on Enhance → Problems with a button to fix it, so nothing is deleted, downloaded again, edited or rebuilt until the owner has seen what Curatarr does and switched that fix on in Settings → Automatic. **Existing installations keep their fixes as they were** (a migration writes down what they did).
- **The default-audio fix and seek repair can ask first.** Files playing a commentary or audio description first, and files Roku can't seek in, are listed on Problems with **Fix**, **Fix all** and **Leave it**, unless their new switches in Settings → Automatic are on.
- **Fixed: Problems' "Files" heading only showed when a show was missing episodes.**

## 0.2.0rc28 (2026-10-26)

- **Search shows the titles straight away**, then adds *What was said* below them as the transcript search finishes, instead of waiting for both before showing anything.

## 0.2.0rc27 (2026-10-26)

- **A title page's pictures open full screen** when clicked, as on the Posters page: its poster (Jellyfin's own or a custom one, and a picture picked for upload before it's saved) and each custom wide tile, background, logo, banner and per-account picture listed beside it. A click anywhere or Esc closes it.

## 0.2.0rc26 (2026-10-26)

- **Picture prompts point the AI to each title's original art** (on by default: *Use each title's original art as a reference*). Each title lists its original poster, background, wide tile, logo and banner found beside its file, and the AI is asked to carry over their mood, colour palette, era, genre feel and visual motifs, taking the feel rather than the layout and none of the actors' faces. Written from the story alone, the pictures lost the feel of the film.

## 0.2.0rc25 (2026-10-26)

- **Changed: shows Sonarr has unmonitored are treated like any other.** Curatarr used to leave them alone (unless it had trimmed them itself), so a show added unmonitored never got its always-keep episodes or the next season as you watched. Now a request monitors the show and only the episodes it asks for, so Sonarr still doesn't download the rest. Shows just added to Sonarr are taken on before Jellyfin lists them whether they're monitored or not. Daily shows are still left alone.

## 0.2.0rc24 (2026-10-26)

- **Fixed: a show just added to Sonarr never got its always-keep episodes.** Curatarr learned of shows only from Jellyfin, which lists a show once it has a file, and the always-keep fill is what would have fetched the first one. A show added to Sonarr in the last 30 days, monitored and with nothing downloaded, is now taken on from Sonarr straight away, in the TV library holding other shows from its Sonarr root folder (or the only TV library), and filled on the next hourly check. Once Jellyfin lists it, it's the same title.

## 0.2.0rc23 (2026-10-26)

- **Removed: the nudity index** (added in 0.2.0rc20). On real films it missed scenes with nudity and flagged clean ones (a shirtless man, a woman at a kitchen table), and neither a larger reading nor a second opinion from a local vision model made it trustworthy. Its setting, the Fun facts section, the card on film pages and the stored results are gone; the `nudity` install extra is dropped from remembered extras on upgrade.

## 0.2.0rc23 (2026-10-26)

- **Removed: the nudity index** (added in 0.2.0rc20). Tested further, its detector missed real scenes and saw ones that weren't there about as surely, so its rankings and timelines couldn't be trusted. The setting, the Fun facts section, the card on each film's page and what it had stored are gone; installs that had the `nudity` extra drop it on upgrade. The downloaded detector (`models/nudenet-640m.onnx` in the data folder) can be deleted.

## 0.2.0rc22 (2026-10-26)

- **Fixed: Fun facts could miss the first nudity rankings for ten minutes.** A visit before the first film was read remembered "nothing yet"; the rankings now show as soon as there's one.

## 0.2.0rc21 (2026-10-25)

- **Fixed: Settings → Enhance failed to open** ("Internal Server Error") in 0.2.0rc20: an apostrophe in the nudity index's description broke the page.

## 0.2.0rc20 (2026-10-25)

- **The nudity index** (Settings → Enhance → Nudity index, off by default; the `nudity` install extra). Curatarr reads each film a frame a second with NudeNet's small detector, checks every frame it flags with NudeNet's large one (downloaded once, 100 MB), both on the server, and notes when bare breasts, full-frontal female nudity and bare bottoms first appear, how many scenes and how long. Tested on twelve films with and without nudity. No picture is kept. One film at a time, about three minutes each, never while Jellyfin is transcoding; animated films and those rated G, PG or Approved are skipped. For administrators: a Nudity section on Fun facts (soonest, most, nudity an hour, films with none) linking to each film's page, where a Nudity card has the details and a timeline.

## 0.2.0rc19 (2026-10-25)

- **The cast is in some backgrounds.** The AI prompts allowed people in a background only if their faces were large enough to recognise, so the agent always left them out. Now about half the titles' backgrounds, where it suits the story, have the cast on the right-hand side, faces large, clear and well lit, with the lower left still kept calm for the title and plot.

## 0.2.0rc18 (2026-10-25)

- **The AI prompts ask for the lettering to be made with the picture.** In the first sets, every title (on the wide tile, banner and logo alike) was in the same plain serif font: the agent made the pictures without text and typed the titles on with code. The prompts now say to make the lettering with the image tool, as part of each picture, the logo with a transparent background.

## 0.2.0rc17 (2026-10-25)

- **The AI prompts ask for the title's own logo lettering.** Asked only for "lettering in the film's style", logos came out in plain fonts. The title, on the logo and wherever else it appears, is now in the lettering of the film's official logo: the same typeface (or the closest match), weight, letter shapes, spacing, colours and effects. The prompts no longer say the pictures mustn't copy the official artwork.

## 0.2.0rc16 (2026-10-25)

- **The AI prompts no longer ask for role portraits.** To keep faces the same across a title's set, they asked the agent to make a head-and-shoulders portrait of each person in costume first: extra pictures Jellyfin never uses, kept in a folder the agent made up. A title's poster already shows them in costume for that story, so it's the reference instead: each wide tile, background and banner is made from their photos plus the poster, and a poster that's still to be made is made and checked first.
- **The AI prompts ask for an extreme take by default**: a new *The look* box on Library → Posters, filled in with an over-the-top movie-poster take (big, intense expressions: terror, joy, rage, romantic or sexual tension, bold composition and lighting), which goes into every prompt. Change it, or empty it for none.
- **The AI prompts ask for only the files listed**: no drafts, test images, extra versions or working references, as image generation is slow and costly and Jellyfin uses nothing else; a picture is made again only when it comes out wrong.

## 0.2.0rc15 (2026-10-25)

- **Fixed: updating to plugin 0.8.0.0 fetched every wide tile again.** A wide tile made from an account's poster was listed as a picture of its own, under a new tag, so the plugin downloaded all of them again (about 700), each drawn afresh, while it already had them. It's the poster's wide version again, as plugin 0.7.0.0 had it, so those files are kept; an account's own wide tile still takes its place. With plugin 0.8.1.0, pictures it already has show straight away after Jellyfin restarts.

## 0.2.0rc14 (2026-10-25)

- **Pressing play moves a file to the front of the line.** What's playing, and the five episodes after it (into the next season too), go first in every queue within seconds: chapters, subtitles, skip markers, TV-friendly audio and the Roku seek index repair, in watching order. Before, the queue only learned what people watch next every ten minutes, from Jellyfin's Next Up and Continue Watching, with two episodes after each, and the seek repair didn't use it at all (it went by when anything in a show was last played, then file order).
- **Fixed: the Roku seek index repair gave up on files with their audio first.** mkvmerge put the video track first, so the check found the copy different from the original and kept the broken file: 201 files (Good Eats, Impractical Jokers, Top Gear and others) still couldn't be seeked on a Roku. It now keeps the file's own track order, and those files are tried again.

## 0.2.0rc13 (2026-10-25)

- **The AI prompts use every reference photo.** They asked for each person's two or three best photos, so the same ones led every picture; the photos are different on purpose. Now each picture leads with the photos that suit it (a different one each time), and photos with a hidden or small face are paired with a clear one.
- **Plugin updates can install themselves** (Settings → Curatarr plugin for Jellyfin → *Install plugin updates automatically*, off by default): when Jellyfin's catalogue has a newer plugin, Curatarr installs it and restarts Jellyfin to load it once nobody has watched anything for 10 minutes, as the banner's buttons do. History records each one.
- The plugin's release can be built again by hand from GitHub Actions for an existing tag, and its builds get .NET from Microsoft's CDN: the usual download server refused every version for hours, so plugin 0.8.0.0's release failed.

## 0.2.0rc12 (2026-10-25)

- **The AI prompts keep the people in your reference photos recognisable.** Cast in place of a story's actors, they came out as generic faces with their general look, or small and turned away. The prompts now ask the agent to pick each person's clearest photos (no sunglasses, nothing far away), make an approved head-and-shoulders portrait of each of them in costume first, build every picture from images rather than a description, keep their own faces, age, build, hair and beards, show faces large and clear (a background or banner goes without people rather than with unrecognisable ones), and compare each face with the photos before saving.
- A reference photos folder that isn't there gets a warning when the prompt options are saved.

## 0.2.0rc11 (2026-10-25)

- **Fixed: chapter and subtitle jobs paused themselves while someone watched.** While Jellyfin was transcoding, Curatarr counted the graphics card's whole load against its target, its own transcription included, so a single subtitle job pushed the GPU to 90%, paused itself, and resumed once it fell back, over and over, with the machine mostly idle. Curatarr's own share (its processes, from `nvidia-smi pmon`) is now left out, as Jellyfin's transcoding runs on the card's own encoder and decoder; only a card that's all but full (98%) counts it again. The Activity card says what it left out ("GPU 12% besides Curatarr's own 78%").

## 0.2.0rc10 (2026-10-25)

- **The AI prompts ask each title only for what it's missing.** With *Skip titles that have them all*, a title that has its poster but not its other pictures was asked for the whole set again, poster included. Now it's asked only for the pictures it lacks, and where its poster is in the import folder the prompt points the AI to it, to match the rest to its cast and style; the new files are named after it, so they sit beside it.
- **Fixed: the AI prompts could include deleted titles.** Titles with no file on disk are left out.

## 0.2.0rc9 (2026-10-25)

- **Every picture of a title, not just its poster.** Custom pictures can be a title's wide tile (the landscape picture in rows such as the Roku app's home rows and Continue Watching), background, logo or banner as well as its poster: uploaded on a title's page (now **Pictures**, choosing which), or imported with a word before the extension (`….thumb.jpg`, `….backdrop.jpg`, `….logo.png`, `….banner.jpg`). Each is for everyone or for chosen accounts, with the original kept to restore; a logo stays a see-through PNG. Library → Posters groups each title's pictures in one tile.
- **The AI prompts can ask for a matching set**: tick the pictures to make, and each title gets the same cast and style across them, each a different scene, with the file name for each. *Skip titles that have them all* skips a title only once it has every picture asked for.
- **Without a picture of its own** (Library → Posters): for an account with its own poster or a ribbon, a wide tile made from its poster (the default, as in 0.2.0rc8) or Jellyfin's own; a background of the poster blurred, or Jellyfin's own (the default); a banner made from the poster, or Jellyfin's own (the default).
- An account's own pictures other than the poster need plugin 0.8.0.0; the banner on every page says when it's out.
- **Click a picture on Library → Posters to see it full screen**; click again or press Esc to close it. The title's name still opens its page.
- **Fixed: a deleted title's custom pictures stayed behind.** Its posters stayed active, Curatarr kept their copies, and the plugin kept listing and storing them. Now, once a title is gone (deleted by Curatarr or outside it, or no longer in Radarr or Sonarr), its custom pictures are retired and Curatarr's copies deleted, and History says so; the plugin drops its copies within a minute. Files in the import folder are left alone.

## 0.2.0rc8 (2026-10-25)

- **Custom posters and favourite ribbons show in rows of wide tiles too**, with plugin 0.7.0.0. Some rows (the Roku app's home rows, *Recently added in My List*, Continue Watching) show a title's landscape picture rather than its poster, so an account's own poster and its ribbon didn't show there. Curatarr now draws a landscape version, the poster at full height on a blurred copy of itself, and the plugin shows it in those rows to the same accounts.

## 0.2.0rc7 (2026-10-25)

### Keeping and letting go

- **Free-space thresholds can be a size** (Retention rules → *Low/Critical free-space threshold as a size*), such as "keep 200 GB free", used instead of the percentage where set. On a 10 TB array one whole percent is about 100 GB, too coarse a step. Cleanup, its reasons, the forecast on Overview and the cleanup preview all use it. ([#2](https://github.com/Copas/Curatarr/issues/2))
- **Leave after watched** (a title's page → Flags, or the API). For one last watch: nothing starts when it's set, and once the film (or a show's last episode on disk) has been watched, by the account you choose or by anyone, it's marked Leaving Soon with the usual notice and rescues. Before, marking it Leaving Soon and then watching it rescued it, so you had to remember to mark it afterwards. ([#1](https://github.com/Copas/Curatarr/issues/1))
- **Leave after watched for a season or one episode, and episode by episode** ([#1](https://github.com/Copas/Curatarr/issues/1)). A show or season can go once its last episode on disk is watched, or each episode as it's watched; a single episode once it's watched (from the title page, or the API with a season's or episode's Jellyfin id). Those episodes leave on their own: the show stays, its poster isn't badged, watching on through the show doesn't rescue them (playing one of them again does), their files are deleted through Sonarr and unmonitored first so they don't come back, and the always-keep episodes never go. Removing the whole show takes over from them.
- **Posters say a title is waiting for a watch**: with the Curatarr plugin, a film or show flagged Leave after watched (or an episode's thumbnail) has an amber "LEAVING AFTER YOU WATCH" tag for the account whose watch counts, or everyone when anyone's does. No plugin update is needed for it. ([#1](https://github.com/Copas/Curatarr/issues/1))
- **Leave after I watch in Jellyfin's web menus**, with plugin 0.6.0.0: for a film, show, season or episode, counting the watch of whoever chose it; **Don't leave after watched** undoes it. ([#1](https://github.com/Copas/Curatarr/issues/1))
- **Never compress** for an external transcoder such as Tdarr: flag a film, show, season or episode, or protect favourites automatically, and Curatarr lists those files at `/api/v1/protected-paths?kind=compress` and, optionally, in a file, for the transcoder's skip list (Settings → Never compress). ([#1](https://github.com/Copas/Curatarr/issues/1))
- **A warning when a Never compress file changes** (Settings → Never compress, and History): its size as Sonarr or Radarr report it is checked at each reconciliation, so a transcoder that ignored the skip list shows up. ([#1](https://github.com/Copas/Curatarr/issues/1))
- **Compression first** (Settings → Compression first, off by default): while an external transcoder such as Tdarr has files queued, being low on space marks nothing Leaving Soon, so recompressing wins the space back before anything is deleted; below the critical threshold cleanup goes ahead. The transcoder reports its queue to `POST /api/v1/compression` with the webhook token, or keeps a file in place while it has work; a signal goes stale after 6 hours. ([#3](https://github.com/Copas/Curatarr/issues/3))
- **A small JSON API for remotes and Home Assistant**: `GET`/`POST /api/v1/titles/by-jellyfin/<itemId>` reads a film's, show's, season's or episode's state and makes the household's choices (Keep, Snooze, Never Purge) or sets the flags, with the webhook token. ([#1](https://github.com/Copas/Curatarr/issues/1))

### Favourite ribbons

- **Favourite ribbons** (Library → Posters, off by default, with the Curatarr plugin for Jellyfin). A gold tag on a title's poster saying whose favourite it is ("★ Sam", "★ Sam + 1"), shown to the accounts you choose: one tick per account for "everyone sees their favourites", or, under *Choose account by account*, a grid of who sees whose (it opens by itself when choices are mixed), and whether accounts see their own (off); along the bottom (the default) or top right, opposite Leaving Soon's tag; names or just a star. It's drawn over whatever poster that account would see, its own custom poster and the Leaving Soon countdown included. No plugin update is needed.
- **Favourite ribbons show who, what's new, what everyone loves, and episodes.** Each ribbon has the round pictures of who favourited it (their Jellyfin profile picture, one uploaded on Library → Posters, or their initials); a red NEW for 7 days after something's favourited; a red "♥ Household favourite" band when 3 or more people favourited it; and favourite episodes get a ribbon on their thumbnails. Each can be switched off or adjusted; no plugin update is needed. Curatarr now records when each favourite was made, and which episodes people favourited.
- **Favourite ribbons are simpler in lists, with names where there's room, and have looks to choose.** In rows of posters a ribbon is now a star and the faces of who favourited it, without the name beside them. On a title's own page, where the poster is big, it lists each full name under a star, one under another (with plugin 0.5.0.0). Library → Posters → Favourite ribbons has *In lists* (faces, "★ Sam", or just a star), *On its page* (names, or as in lists) and *Colour* (gold, silver, teal, purple), with a preview of each. Earlier settings carry over.
- **Favourite ribbons can go along the top**, clear of a film's title at the bottom of most posters. A Leaving Soon countdown stays visible, with the ribbon just below it.
- **The ribbon previews use a real poster** (the latest favourite's) instead of a grey box.
- **Fixed: an account's own poster hid the Leaving Soon countdown.** Everyone else saw "7 DAYS LEFT" on Jellyfin's poster, but an account with a custom poster of its own saw it without the banner, so it couldn't tell the title was going. Curatarr now draws the banner on the account's poster too, with a new tag each time its words change so apps fetch it again; no plugin update is needed.

### Accounts, the Jellyfin plugin and contributors

- **A banner says when the Jellyfin plugin has an update**, on every page for admins: **Update** has Jellyfin download it, and then **Restart when nobody's watching** restarts Jellyfin to load it once nothing has played for 10 minutes (or **Restart now**). It says when Curatarr's features need the new version.
- **Fixed: a plugin update waiting for a restart switched off what needs the plugin.** Jellyfin lists the version still loaded as "Superseded" until it restarts, which Curatarr took for the plugin being disabled, so AAC tracks for browsers stopped being added and Settings said the plugin was off.
- **Hidden Jellyfin accounts can be kept out of Curatarr** (Settings → Integrations → Hidden Jellyfin accounts). Accounts hidden from Jellyfin's sign-in screen can be shown like any other (the default), left out of Curatarr's pages (never listed or named, while their watching still keeps titles), or ignored completely (not read at all, so a title only they watch can become Leaving Soon).
- **The Jellyfin plugin's version history says what changed.** Each plugin version has notes in this changelog, which Jellyfin shows as the version's changelog and GitHub as its release notes (filled in for every release so far); a plugin release can't be tagged without them. The plugin's description in Jellyfin's catalogue covers everything it does, not only Delete.
- **For contributors:** `AGENTS.md` sets out how changes are made here (tests before every commit, changelog entries, commits under the author's own name, keeping the repository anonymous, releases), for people and coding agents alike. GitHub now runs the tests and linters on every push, and checks the Jellyfin plugin's version has notes as soon as it changes.

## 0.2.0rc6 (2026-10-24)

### Custom posters

- **Custom posters** (Library → Posters). Upload a picture on a title's page (Poster), or have Curatarr pick up pictures from an import folder, matched to titles by their file names (`The Big Lebowski (1998).jpg`, `08_the-big-lebowski.jpg`; a year either side counts). The poster each replaces is kept, and **Restore original** puts it back (a picture that was already showing when imported restores to the provider's poster). Leaving Soon draws its countdown on a custom poster. **Make them with an AI** writes prompts for an image-making AI agent, in batches: which titles (an account's favourites, every film…), each with its year, genres, plot and the file name to save it as in the import folder, and where to find reference photos of people to cast, with their consent.
- **A poster for one account** (prototype; needs the Curatarr plugin for Jellyfin). On a title's Poster panel, choose *Only for* an account: that account sees the picture as the title's poster in every Jellyfin app, and everyone else keeps the usual one. Jellyfin has one poster per title, so the plugin swaps the poster's image tag in what's sent to that account, and serves the picture (resized and cached by Jellyfin like its own) when an app asks for that tag; Curatarr lists the posters for it at `/api/v1/jellyfin/posters`, with the webhook token.
- **Imported posters can be for chosen accounts** (Library → Posters → *Imported posters are for*). Each picture in the import folder becomes those accounts' own poster, and everyone else keeps the usual one: where an imported picture was everyone's poster before, Jellyfin's own goes back on for them (the saved original, or the metadata provider's poster when Curatarr has none). Changing who they're for looks at every picture again.
- **Library → Posters shows one tile per picture**: a poster several accounts have is one tile listing each account with its own Remove, and **Remove for all**. Fixed: the page's title in the browser tab showed a script tag.
- **A poster you pick shows before it's uploaded**, in the title's Poster panel, and the panel says whether the large picture is what everyone sees or what everyone else sees.

### Plays smoothly on every device

- **Each device plays what it can play as it is** (plugin 0.3.0.0). Jellyfin plays the default audio track and a title's first copy whatever the device can decode. The plugin now asks Jellyfin's own stream builder, with the device's profile, how each copy and each audio track in the same language would play, and points the player at the one needing the least work: a browser gets a stereo AAC track instead of AC3 converted on the fly, and of two copies of a film, each device gets the one it plays directly. Tracks and copies picked by hand, other languages and commentaries are left alone.
- **Stereo AAC tracks for web browsers** (Settings → Enhance, on by default with the plugin): added last and not default beside AC3, E-AC3 and DTS, so TVs keep their surround track. TV-friendly audio's rows are now *Playable audio*.
- **AAC tracks go where browsers will play them, not to every file.** Each one rebuilds a file behind Jellyfin's thumbnails, so the whole library would take a month (the estimate said 30 days). Curatarr now notes who watches in which app; for the people who mostly watch in a web browser, their next episodes and what they're partway through get the track, topped up as they go.
- **A commentary or audio description isn't the default track any more** (Settings → Enhance, on by default): the film's own soundtrack in the same language is made the default, in place.
- **Fixed: seeking on Roku started some episodes over.** When chapters (or a track change) didn't fit at the start of an MKV, mkvpropedit moved its seek index pointer to the end, where Roku players don't look. Curatarr now rebuilds such a file straight after editing it (a copy with mkvmerge; nothing re-encoded), and **Seeking on Roku** (Settings → Enhance, on by default) repairs files already like that in the background, what's being watched first.
- **TV-friendly audio no longer forgets a track it added** when the database is briefly busy: the record is retried once, since the file is already rewritten and Radarr then reports the new track.
- **Fixed: TV-friendly audio and the seek repair skipped every unlinked episode** whenever any Jellyfin app was open. An episode not yet linked to Jellyfin has no item id, and an app playing nothing has no now-playing id, so they matched and each looked like it was playing. Idle apps are ignored now, and an unlinked file is matched by its file name.
- **Fixed: TV-friendly audio stalled behind the Roku seek repair.** Both wait for Jellyfin's thumbnails under one limit, and the repair (thousands of files) took every free spot. It now leaves the last spot for audio while audio has work. The overall estimate also treats the two as one queue with a joint pace from the last day, and names work that finished nothing in a day instead of using an older, slower pace (which had said 4 days).
- **File rebuilds wait for Jellyfin's scrubbing thumbnails.** A rebuilt file (TV-friendly audio, the Roku seek repair, removing other languages) is new to Jellyfin, which drops its thumbnails and makes them again, minutes per file. Curatarr was rebuilding far faster, leaving hundreds of titles without thumbnails and the nightly task running for a day. Now it starts another rebuild only while fewer than three rebuilt files are still waiting for theirs (Settings → Enhance → Jellyfin thumbnails, on by default).
- **Rebuilds made while editing chapters or track labels count toward thumbnail pacing too** (when an edit leaves the seek index where Roku can't reach it and the file is rebuilt).

### Leaving Soon and the Jellyfin plugin

- **The Curatarr plugin for Jellyfin** (in `jellyfin-plugin/`, released separately as `plugin-v…`): Delete in any Jellyfin app asks Curatarr first, through a new endpoint, `POST /api/v1/jellyfin/delete`. With the plugin, Delete in any Jellyfin app marks a film or show Leaving Soon instead of deleting its files behind Radarr's and Sonarr's backs. It uses the webhook token.
- **Install the Jellyfin plugin from Settings, in one click**: **Install in Jellyfin** (which says who's watching first) adds the plugin's repository to Jellyfin, installs it and restarts Jellyfin; as soon as Jellyfin is back, Curatarr finds an address Jellyfin can reach it at (tested through the plugin itself) and gives the plugin that and the webhook token. Nothing to type or copy, and it works wherever Jellyfin runs. A plugin installed by hand is connected with **Connect**, no restart. The token is given again whenever it changes, and the repository brings plugin updates.
- **Leaving Soon and Delete, both, from Jellyfin** (plugin 0.2.0.0). Deleting a title that's already Leaving Soon deletes it now, through Radarr or Sonarr, in every Jellyfin app. In the web app, the menu has **Leaving Soon** beside **Delete**, and Delete there deletes straight away; this needs the File Transformation plugin, since only the web app's menus can be changed. Both are for whoever Jellyfin lets delete the item.
- **The Jellyfin plugin has Curatarr's logo** on its card in Jellyfin's plugin list (plugin 0.1.1.0), in place of the generic puzzle piece.
- **A Leaving Soon collection in Jellyfin** (Settings → Household, on by default): titles join when they're marked Leaving Soon and leave when kept, watched or deleted. It's created as "Leaving Soon" and known by its id afterwards, so renaming it is fine.
- **The Leaving Soon collection has a poster**: four of its titles' posters under a red LEAVING SOON band, redrawn when the titles change (Jellyfin draws nothing for a collection made through its API).
- **Leaving Soon posters get a red countdown tag** in the top-left corner, like a streaming service's: "14 DAYS LEFT", then "1 DAY LEFT" and "LAST DAY", redrawn once a day. The film's own title stays visible. Titles awaiting review with no deletion date still say LEAVING SOON.
- **Leaving Soon shows on every picture apps use**: the poster (red tag, top left), the wide home-screen card (shaded red ribbon along the bottom) and the backdrop behind a title's page (a small tag, top right). Each is restored on its own when the title stays.
- **The backdrop's Leaving Soon tag sits lower and further in**, below the header buttons phone apps draw over a title's backdrop and inside the sides they crop.
- **Overview's Leaving Soon summary has a card of its own**, above Needs you. At the foot of the Needs you list it read as part of the row above it (a show listed for misfiled episodes looked like it was leaving).
- **Leaving Soon titles no longer sit in Overview's Needs you.** They're decided (they go unless someone watches), so Overview shows one line instead: how many, how much space, and when the first goes, linking to Review.
- **Fixed: Overview's Leaving Soon line never said more than 5 titles.** It was counted from the upcoming list, which stops at five; it counts every title Leaving Soon now (14 here, not 5).
- **Fixed: a title's page could show an old day count** ("9 DAYS LEFT" on the backdrop beside "8 DAYS LEFT" on the poster). Jellyfin adds an uploaded backdrop to a title's backdrops instead of replacing the first one, so every daily redraw of the tag left the old one behind: titles had around 20 tagged copies (one had 421), apps that rotate backdrops showed whichever came up, and Keep left tagged copies behind. After each upload the other copies of that picture are now deleted and the new one made first, and a one-off pass deletes the copies already there, on restored titles too.
- **Fixed: a Leaving Soon title could be cancelled by viewing from before it was marked.** The hourly check reports plays it finds in Jellyfin, including ones already counted; only viewing after a title was marked cancels its removal now.
- **Fixed: Leaving Soon banners vanished after a Jellyfin metadata refresh** that replaced images. Curatarr checked a poster once and then assumed the banner stayed. It now notices replaced artwork, badges the new poster, and restores to the new art when the title is kept.
- **Fixed: Leaving Soon pictures were re-uploaded again and again** (1,430 times in a day). Jellyfin's tag for an uploaded image changes a while after the upload, which read as the artwork having been replaced, so the badged picture was saved as the original and badged again. The picture itself is compared now. Pictures this affected are repaired by having Jellyfin download the artwork afresh, and restored that way if the title is kept first.
- **Fixed: a Leaving Soon poster could be badged twice at once** when the web app and the worker reconciled artwork at the same moment, which could save the badged poster as the one to restore. Applying a badge now takes a short lease per title.

### What to watch next

- **What people will watch next is got ready first.** The next episodes of shows people are watching, and what they stopped partway through, go to the front of the job queue, so a new episode has its chapters, subtitles and recap marker by the time someone reaches it.
- **Something stopped in its credits counts as watched** (Settings → Enhance → Skip markers, on by default). Jellyfin counts a film as watched only past 90%, and long end credits kept finished films in Continue Watching (Wrong Turn, 9 minutes from the end, its last line 8 minutes before that). When someone stops a film or episode in its credits (Intro Skipper's marker), or after its last line of dialogue with only a few minutes left (twelve for a film, three for an episode), it's marked watched for that person. Anything stopped mid-film, or still playing, is left alone; History lists each one.

### Bad downloads, fixed automatically

- **Automatic fixes are on by default** (Settings → Automatic), since each acts only when it can be confident. Installs that saved the page keep their choices.
- **Episodes Sonarr filed under the wrong episode are put right.** Every half hour the last two weeks of imports are checked for files whose download name carries another episode's title; what's said in the file is compared with each episode's summary. When both agree, the file is moved to the right episode in Sonarr and renamed, and the episode it vacated is searched for again (or unmonitored when scene numbering would repeat the mix-up). A slot that already has a file must hold the same episode before the worse copy goes, and a season shifted by one is fixed one slot at a time, each as soon as the slot before it is free. Anything less certain is listed on Problems.
- **A misnumbered release is blocklisted before the vacated episode is searched for.** When the release itself carries the number of the slot it was filed under (a group's "S03E03" that is really S03E02), searching for that episode downloaded the same file straight back.
- **A replaced film is watched until its new copy arrives.** Replacing a film (no English audio, burned-in subtitles, a broken file) deleted it and asked Radarr once; when that download failed, or the film was unmonitored in Radarr, it was left with no file. Now the film is monitored first, searched again every 6 hours if nothing is downloading (3 searches), put back to how it was when a copy arrives, and Activity says so when none does.
- **A film deleted while it's on one of Radarr's import lists no longer comes straight back.** Curatarr adds a Radarr import exclusion for it, so the list's next sync doesn't add and download it again. Adding it by hand or through Seerr still works.
- **Fixed: episodes were judged "cut short" against the whole show's runtime.** Sonarr lists one runtime per show, but episodes vary (a 22-minute episode of a show listed at 44, a 7-minute Love, Death & Robots short). With automatic replacement on, good copies were replaced over and over: 404 replacements in a week across 101 files, one episode 29 times, each blocklisting a good release. Episodes are now judged by their own listed runtime (not at all when Sonarr has none), and episodes flagged by the old rule are checked again, dropping any Replace waiting on it.
- **Fixed: good copies of a short episode were replaced one after another.** Sonarr lists one runtime for a whole show, so a 32-minute finale listed at 43 looked cut short; with automatic replacement each new copy was flagged and replaced too (six times in a day, every release blocklisted). A copy that runs as long as one already replaced for being short is now accepted (the listing is wrong), and a Replace whose file was already replaced finishes without blocklisting.
- **Fixed: a slow delete made a Replace blocklist each new copy.** Sonarr took over a minute to delete a file from a network share, so the Replace gave up; retried every cycle, it blocklisted whatever had been grabbed most recently (by then the new copy) and failed again, because the file was gone. A file already gone now counts as deleted, deletes may take five minutes, and a retried Replace never blocklists twice.
- **A search for a show deleted from Sonarr stops instead of retrying every hour** (it had failed 96 times). Sonarr's "not found" ends it, and History says the show isn't in Sonarr any more.
- **Fixed: "Reset to minimum" monitored specials that were never downloaded.** Specials are left alone, so they're kept, but monitoring them had Sonarr fetch them for a show that was meant to stay at a few episodes. Only specials already downloaded are monitored again now.

### Subtitles, skip markers and progress

- **Text subtitles for files whose English subtitles are only pictures** (Settings → Enhance → Subtitles, on by default). Blu-ray (PGS) and DVD (VobSub) subtitles are pictures that TV apps such as Roku can't draw, so Jellyfin burns them into the video: turning them on restarts it, it's transcoded, and seeking is slow. Such files now get a generated text track too; the picture track stays. Files checked before (counted as having subtitles) are looked at again in the background, a few each minute; here that's about 57 films and 940 episodes.
- **One overall progress bar** for everything Curatarr is working through (chapter jobs, skip-marker checks, TV-friendly audio, the Roku seek repair): items done and left, and when the slowest should finish, saying which one that is and when its time is rough (rebuilds wait for Jellyfin's thumbnails). It sits at the top of Overview and of Enhance's Activity; the separate bars stay below.
- **Overview's Library care shows the progress bars too**: chapter jobs and skip-marker checks still to go, with about how long.
- **Skip-marker checks get a progress bar** on Enhance with a finish estimate from the last hour's pace. The existing bar only counted chapter jobs, so it vanished once those were done although thousands of checks were still queued.
- **Overview's Library care matches Enhance**: the same rows with the same names, TV-friendly audio split into films and episodes (it was one combined figure), Seeking on Roku added, and the queue labelled as jobs.
- **Enhance's To do buttons say what they'd do.** "Scan N new files" scans only files not scanned yet (new files are scanned on their own anyway), with a separate "Rescan all files" that asks first; "Generate subtitles for N" and "Check skip markers on N more" show how many they'd add and appear only when there's something to add; "already queued" is plain text, not a button-like chip.
- **Skip-marker checks use every free job slot.** They ran in a single slot whatever the job limit, so with thousands queued and few chapter jobs, "up to 5 at a time" meant one. Now one slot is always theirs, chapter jobs come next, and any slots left over take more batches (each with episodes of its own).
- **Fixed: new imports waited behind a subtitle backfill, and the overall bar didn't count subtitles.** Subtitle jobs always ran first, which suited ones that reuse a saved transcript (seconds each) but not the picture-subtitle recheck's, which need transcribing (minutes each): 20 new imports sat a day behind 1,500 of them, and the bar showed only those 20, "measuring the pace". Subtitle jobs that need transcribing now run after chapter jobs, and subtitles are part of the overall bar with their own pace.
- **Fixed: files a library scan had settled never got subtitles or skip-marker checks.** Both are chained after a file's chapter job, and a scan marks files with chapters of their own, too short for chapters, or not MKV as handled, so no chapter job ever ran for them: 825 files here were left "needing subtitles" with nothing queued. The hourly pass that queues new files now queues those follow-ups directly (when subtitles are on for the library, and for the existing library only when that's switched on).
- **Fixed: skip-marker checks could stop entirely.** A chapter job waiting on a file that couldn't be found counted as chapter work in progress, which holds back checks that need new transcription, all of them here, for as long as it waited. Waiting jobs no longer count. And a film or episode Radarr or Sonarr answer "not found" for (removed) closes its job instead of waiting a day for a share that isn't offline.
- **Fixed: the English subtitles bar read 100% while subtitle jobs were still waiting.** Files with a subtitle job queued or running were counted neither as done nor as to do, so 700 waiting files dropped out of the total. They count as still to go now, and Enhance's Needing subtitles shows them with how many are queued.
- **Fixed: the finish estimate read 20 days after an hour of playback.** Subtitle and skip-marker estimates used the last hour's pace, and an hour mostly paused for people watching (3 subtitles done) made 1,486 left look like 20 days. They use the best of the last hour's, six hours' and day's pace now.
- **Curatarr says when a graphics card goes unused.** Settings → Enhance names the NVIDIA card it finds and whether transcription uses it; Enhance shows a notice when an install has faster-whisper but not the CUDA libraries (`EXTRAS=chapters` on a machine with a card), which transcribes several times slower on the processor. Reinstall hints suggest `chapters-gpu` only where there's a card, and `chapters` otherwise. The installer says so too when it finds a card.
- **The job limit's GPU reading says when it isn't counted.** GPU use only limits jobs while Jellyfin is transcoding; otherwise Activity showed, say, "GPU 92% … aiming under 85%: room for 4", which read like a mistake.
- **Work no longer stops for as long as anyone is transcoding.** The graphics card's load was read as the busier of its compute and its video decoder; two Jellyfin transcodes kept the decoder at 97% (compute 15%, CPU 14%), so all work stayed paused though Curatarr's jobs weren't what kept it busy. While Jellyfin transcodes, scene detection now decodes on the processor and the decoder isn't counted; Activity shows it as Jellyfin's.
- **Fixed: the worker could stay paused for good after someone started watching.** Pausing for viewers suspends the tools jobs run, and it suspended one the worker itself had started (a reconcile reading a new import). The worker is what lifts the pause, so it waited on that tool forever: nothing ran for 14 hours, long after playback ended. Only background jobs' tools are suspended now, and a pause left behind by a stopped worker no longer shows as "Paused" on Overview.
- **An unexpected job error says what it was**, with the details under a link, instead of "see the worker log" (which the web app can't show).
- **Fixed: a chapter job failed when the database was busy.** A lock hit during an autoflush (a reconcile holds the write lock for a couple of minutes) surfaced as a different error and was recorded as a failure; the job is put back in the queue instead.
- **Fixed: background jobs failing with "database is locked"** on SQLite. Smart Chapters and skip-marker checks on TV episodes left a change unsaved before reading the rest of the series, which then held the database's write lock through transcription and every Ollama call, often for minutes. File checks, dub checks and the web app's saves failed in the meantime. Changes are now saved before any slow step.
- **Fixed: Enhance's Activity panel failed to load** when a subtitle check listed there was queued again while the page was being drawn (the picture-subtitle pass requeues many at once). It shows "queued again" instead.

### Library, search and dates

- **Library → Free up space**: mark films and shows Leaving Soon by hand, sorted by space freed, untouched longest, oldest or most recently watched, and filtered to watched or unwatched titles. Nobody plays it in the notice period and it goes (shows are trimmed to their always-keep episodes).
- **Free up space** remembers each person's last filter and sort, and can show what one person watched (everyone active in the last 90 days is listed), most recent first.
- **Remove this film** on a film's title page: marks it Leaving Soon on request, with the poster badge and notice period, then deletes it through Radarr unless someone plays it or you choose Keep.
- **Posters in another language are swapped for ones in the metadata language** (Settings → Household, on by default). A new release often has only foreign posters on TMDB when it arrives, and Jellyfin keeps the one it took. Once a day, films and shows released in the last year are compared with TMDB's posters; one in another language is replaced when TMDB has one in Jellyfin's metadata language. Posters chosen by hand and Leaving Soon posters are left alone.
- **Favourites show who chose them**: a gold star with the names of everyone who favourited a title in Jellyfin, on its page, in Review, Free up space, Browse titles and Shows by size.
- **Search results highlight what was searched**: the words of a quoted phrase, and the other search words in any form.
- **Search by what was said: words in "quotes" are an exact phrase**, said as written (whole words, in order). Without quotes, lines with most of the words still match as before.
- **Dates and times read the way people say them**, everywhere they're shown: "today at 5:55 PM", "tomorrow at 4 PM", "Wednesday at 3:21 AM", "last Monday", "Oct 31" (with the year only when it isn't this year's), in the viewer's own time zone and 12- or 24-hour style. Hovering shows the full date and time.

## Jellyfin plugin

The Curatarr plugin for Jellyfin has releases of its own (tagged `plugin-v…`), installed and updated from Jellyfin's plugin catalogue once Curatarr adds its repository. Each version's notes below are what Jellyfin shows as its changelog, and the release page's notes.

### 0.11.0.0 (2026-11-19)

- **Skip segments from Curatarr**, a first step to retiring Intro Skipper. A new setting, **Serve Curatarr's skip segments** (off by default), makes the plugin a Jellyfin segment provider named Curatarr: intros, credits, recaps and previews as Curatarr keeps them (with Curatarr 0.2.0rc143 or later). Turn the Curatarr provider on in each library's settings (and Intro Skipper's off), and the skip buttons in Jellyfin's apps come from Curatarr. Changes reach Jellyfin within a minute.

### 0.10.0.0 (2026-11-10)

- On a show, the web menu's item is **Reset to minimum** (trim it to its first episodes) instead of Leaving Soon, since Delete removes a show (with Curatarr 0.2.0rc128).
- When Curatarr keeps a title (Never Purge, or a reason of its own), the web app shows Curatarr's reason, not only its own "check write access" error.

### 0.9.0.0 (2026-11-09)

- Fixed: the web app's Leaving Soon and Leave after I watch menu items never appeared. Jellyfin sends the plugin's answers with capitalised names ("CanLeave"), and the menu looked for "canLeave".
- Delete in the web app says what Curatarr did ("… is being deleted.", "… is Leaving Soon."). Before, nothing showed, and the title stayed listed, so it looked as if nothing had happened.
- A film Curatarr deletes leaves Jellyfin's library a few seconds after its file is gone, not at Jellyfin's next library scan, a few minutes later. Only the library entry is removed; files are left to Radarr.
- Fixed: asking for a title's menu with an API key instead of a signed-in account was an error; it now answers that there's no menu.

### 0.8.1.0 (2026-10-25)

- After Jellyfin restarts, the account pictures already downloaded show straight away, and new ones as they arrive. Before, nobody saw their own pictures until every download had finished, which after the update to 0.8.0.0 took several minutes.

### 0.8.0.0 (2026-10-25)

- An account can have each of a title's pictures of its own, not just the poster: its wide tile (Thumb), background (Backdrop), logo and banner, swapped into what's sent to that account, including a show's background, logo and wide tile on its episodes and seasons. An account's background goes first among the title's backgrounds. A logo is served as a PNG, keeping its see-through background.
- Needs Curatarr 0.2.0rc9 or later for pictures other than the poster; with older ones, it works as 0.7.0.0 did.

### 0.7.0.0 (2026-10-25)

- An account's own posters and favourite ribbons show in rows of wide tiles too (the Roku app's home rows, Continue Watching), where apps use a title's landscape picture (its Thumb) rather than its poster. Curatarr draws a landscape version, and the plugin puts its tag in for the Thumb and serves it.
- Needs Curatarr 0.2.0rc8 or later for the landscape version; with older ones, wide tiles show the usual picture as before.

### 0.6.0.0 (2026-10-25)

- **Leave after I watch** in the web app's menus (with the File Transformation plugin), beside Leaving Soon: for a film, show, season or episode Curatarr knows, it's marked Leaving Soon once the account that chose it has watched it. **Don't leave after watched** undoes it. Only for people Jellyfin lets delete the item.
- Needs Curatarr 0.2.0rc7 or later for the new item; with older ones the menu is as before.

### 0.5.0.0 (2026-10-25)

- A favourite ribbon can look different on a title's own page, where the poster is shown big: Curatarr draws a second version listing each name, and the plugin serves it when an app asks for a poster at least 300 pixels wide (the Roku app asks for 295 in lists and 300 on a title's page). The width is *LargePosterWidth* in the plugin's settings.
- Needs Curatarr 0.2.0rc7 or later for the second version; with older ones, posters work as before.

### 0.4.0.0 (2026-10-24)

- Each account can have posters of its own. With Curatarr's custom posters for one account, that account sees its poster in every app (web, phone, TV, Roku), and everyone else sees the usual one.
- How: in item details sent to that account, the poster's image tag is swapped for one standing for the account's poster (a show's poster on its episodes' cards too), and an image asked for with that tag is served from Curatarr's picture, resized and cached by Jellyfin like its own. The list is fetched from Curatarr every minute.
- New setting: *Show each account its own posters* (on).
- Needs Curatarr 0.2.0rc6 or later for posters; older Curatarr versions work as before.

### 0.3.0.0 (2026-10-23)

- Each device plays the copy and audio track it can play as it is. When an app asks how to play a title, the plugin asks Jellyfin's own stream builder, with that device's profile, how each copy and each audio track in the same language would play, and points the app at the one needing the least work (played as it is, then copied into another container, then converted).
- A web browser plays the stereo AAC track Curatarr adds instead of having AC3 or E-AC3 converted while it plays; of two copies of a film, each device gets the one it plays directly.
- Commentaries and other languages are never chosen, and a track or copy picked by hand is left alone.
- New setting: *Play the copy and audio track each device can play as it is* (on).

### 0.2.0.0 (2026-10-23)

- Delete on a title that's already Leaving Soon deletes it now, through Radarr or Sonarr, in every app.
- The web app's menu for a film or show Curatarr manages has **Leaving Soon** beside **Delete**, and Delete there deletes straight away. Needs the File Transformation plugin (only the web app's menus can be changed); a setting switches it off.
- Only for people Jellyfin already lets delete the item.

### 0.1.1.0 (2026-10-23)

- Curatarr's logo on the plugin's card in Jellyfin's plugin list.
- Works with Curatarr's one-click **Install in Jellyfin** (Settings), which installs the plugin, restarts Jellyfin and connects the two, with no address or token to type.

### 0.1.0.0 (2026-10-23)

- First release. Delete in any Jellyfin app asks Curatarr first: a film or show Curatarr manages is marked Leaving Soon instead of having its files deleted behind Radarr's and Sonarr's backs, so it leaves through them at the end of the notice period and can still be saved. A title Curatarr must keep (Never Purge) can't be deleted; episodes, music and anything Curatarr doesn't manage are deleted by Jellyfin as usual.
- Settings: Curatarr's address and webhook token, and whether a delete fails while Curatarr can't be reached.

## 0.2.0rc5 (2026-10-17)

- **TV-friendly audio** (Settings → Enhance, off by default): films and episodes whose main audio is DTS, TrueHD or FLAC get an AC3 copy as the default track, beside the original, so Rokus and TVs that can't play those play the film directly instead of converting it (which can leave the Roku app restarting at one spot). Only that track is encoded; the file is replaced only after the copy checks out.
- **Automatic fixes** (Settings → Automatic, all off by default): replace problem files, films with no English audio and files of another show with the same name, and search once for always-keep episodes that never arrived, without asking. Each is tried once; when it doesn't work (no better copy, or still missing after the search) the item is dropped quietly and Activity says so. Overview shows one line about what was handled instead of a row per item.
- **Needs you only lists what needs you.** Replacements being looked into and searches in progress stay on Enhance → Problems, off Overview.
- **Cleanup listens to the household.** Settings → Household, with a note on each title's page and in Review saying why:
  - **Seerr requests** (optional integration): a requested title is kept until whoever asked has played it, for up to 90 days.
  - **Rewatched titles** (Jellyfin play counts) go to the back of the line, like favourites.
  - **Import-list arrivals** nobody has played get a 7-day grace period and go first. Radarr's lists are recognised directly; Sonarr's by a tag on the list.
  - **Seasonal shelves:** Halloween and Christmas titles (TMDB keywords, or watched mostly in that season before) are kept through their season and the two weeks before; optionally, ones Curatarr removed are added back to Radarr before their season.
- **Shrink instead of delete.** Films of 4 GB or more can be swapped for a copy half the size or smaller, from Review or the film's page. Curatarr checks such a copy exists first and changes nothing otherwise.
- **Disk forecast** on Overview: how fast each disk is filling, roughly when it reaches the low free-space mark, and what cleanup would take first then.

- **Sonarr or Radarr is enough.** A TV-only or film-only setup no longer needs the other: setup is complete with Jellyfin and either one, discovery skips the one that isn't set up, and Overview doesn't warn about it. One that's set up but stops answering still stops discovery, so nothing it manages is unmatched by mistake.
- **A new README** leading with what Curatarr needs and what it does, with new screenshots.
- **Replace checks there's something better first.** Replace (English dubs, Problems, wrong shows) used to blocklist the release, delete the file and then search, which could leave no copy at all when nothing better existed. Now the request is queued and the worker asks Radarr or Sonarr for releases first; the file is replaced only if one would be taken once the current file is gone (not the same release, and not one more part of a split film). Automatic replacement works the same way.
- **Buttons show what they started.** After **Replace** the row says "Looking for a better copy…" with **Cancel**; if nothing better exists it says so, with the date checked, and **OK** drops it (Replace isn't offered again); a replaced file leaves the list. **Search once** shows "Searching…" and later "Still missing after searching", **Request now** on a show's page shows "Requested …, waiting for N episodes" until they arrive, and **Check skip markers** and a scan waiting on file discovery show a status until the worker picks them up.
- **Changing a key or token asks first.** Revoking or regenerating the API key, and replacing the webhook token, ask in place before cutting off whatever uses them.
- **Shows whose files are another show with the same name** are flagged on Problems and Overview: most files' names carry a year that isn't the show's, or the audio is in another language with no English track. **Replace** checks the right show's releases exist first, then blocklists these, deletes the files, searches again and has Sonarr ignore releases carrying the wrong year.
- **Always-keep episodes that never arrived** are listed on Problems and Overview, with **Search once** (monitors just those episodes, so nothing else downloads) and **Leave them missing**. Monitoring a show no longer downloads leftover episodes Sonarr still had monitored inside it.
- **Wrong episodes reach Overview.** Episodes whose transcript fits another episode, or whose default audio isn't English, are listed on Overview with their buttons, and the Wrong episodes tab appears (with a count) whenever any are flagged.
- **Series cleanup is called a reset**, not a deletion, in History and on Overview. Reset unwatched no longer offers shows the worker would refuse, and says which always-keep episodes are missing when it skips one.
- **Split films.** Replacing one part of a film split across files ("Part.2", "CD1", "Part.II") has Radarr ignore split releases for that film, so the other part doesn't come straight back.
- **Progress groups failed jobs by why**, each group with its own **Try these again**. Files waiting for their share count as waiting, not failed, and **Try all again** also clears queued failures.
- **Jellyfin links** beside every title name: Overview, Problems, English dubs, search, transcript search, activity and Fun facts.
- **Fun facts are rates.** Every ranking is per hour or per minute, so long-running shows don't win by size. New: **Who gets talked about** (names said most per hour), **Shouty**, **Biggest vocabularies** (distinct words per thousand), **Slow burners** (longest wait for the first word), **Sounds of silence** (longest gap with nobody speaking) and **Non-stop talkers** (longest stretch without a pause). Theme songs, other-language transcripts and generic phrases are left out. **Catchphrases** finds each show's longest phrase that recurs across its episodes, without the show's own name, for every show, ordered by what's watched and then by how often it's said.
- Fixed: Overview's "Needs you" rows could run outside their card, and title pages' episode rows could widen past a phone screen.
- **Fixed: "database is locked" for minutes at a time.** Removing other languages from a film saved nothing before rewriting the whole file, which takes minutes on a network share, so SQLite's write lock was held throughout and the web app, webhooks, the worker and chapter jobs waited and failed. It saves first now. Tests check from a second connection that the database is free while files are rewritten, frames are read and Radarr is asked.
- **A network share that drops no longer fails hundreds of jobs.** When a file can't be found and Radarr or Sonarr still have it (or can't be reached either), the job waits and retries every ten minutes, failing only after a day. Jobs that failed this way before are retried by themselves once their file can be read again, and the dub and file checks skip unreachable files instead of recording them as checked. Progress's Failed list has **Try all again**.
- **Pause all work** (Enhance → Progress) for 1 hour, 4 hours or until resumed, to free the graphics card and processor for something else: running jobs are stopped and requeued, nothing new starts, and Ollama unloads its model. A banner on every page shows the pause with Resume now.
- **A file that's gone on purpose isn't a failure.** When a job can't find its file, Curatarr now asks Radarr or Sonarr first: if they have no file either (Curatarr replaced it for having no English audio, say, or it was deleted), the job closes quietly and the next copy is processed when it arrives; if the file was renamed or upgraded, Curatarr follows it. Failures recorded before this are cleared the same way in the background. Each failed job on Progress now has **Try again**, **Find another copy** (a Radarr or Sonarr search) and **Ignore**, and says when Curatarr itself replaced the file.
- **Fixed: the Progress tab's count of failed jobs didn't match the page.** The badge counted every failed chapter job; the page left out files that couldn't be read at all, and never listed any. Both now count the same files, and Progress lists them with the reason. A file that's shorter than listed because its name marks it as one part of a split release ("Part.2", "CD1") now says so on Problems.
- **Clicks show they registered.** Any button or link shows a spinner and a loading bar runs along the top while the next page loads, and a form can't be sent twice by clicking again.
- **Fixed: pages hanging and "Internal Server Error" while the new background checks ran.** The file check held SQLite's write lock while it read frames (and the dub check while it listened), so web requests and Jellyfin webhooks waited until they timed out. Both now save before the slow part, transcript counting writes in short batches, and the web app serves several requests at once (`--threads 4`; takes effect on install).
- **Library → Fun facts**, for everyone in the household: films and shows ranked by what's said in them (most swearing per hour, f-bomb champions, squeaky-clean films and the cleanest shows, bloodthirsty talk, panic stations, chatterboxes and strong silent types, hopeless romantics, manners and questions), each show's catchphrase, and library-wide totals. Counted once per transcript in the background, without the GPU.
- **Enhance → Problems: burned-in subtitles and broken files.** A background check (on by default, a few files at a time, standing aside during playback) looks at films for subtitles drawn into the picture, which can't be turned off: a line or two of outlined text centred near the bottom while people talk, and not during silences (using the saved transcript, or evenly spaced frames without one). It also looks at films and episodes for files shorter than Radarr or Sonarr lists, pictures that stop well before the end (incomplete downloads), films nobody speaks in after the first part, and decoding errors. Problem files are listed on Problems and Overview with **Replace** (blocklist the release, delete the file, search again through Radarr or Sonarr) and **Keep**; Settings → Enhance → File problems can replace them automatically. Only frames and a few seconds are read; nothing is re-encoded.
- **Library → Collections.** Film series you have part of, nearly complete ones first ("You have 5 of 6"), with the missing films ticked ready to add to Radarr using the series' own quality profile and folder; unreleased films are listed as coming. **Follow series** turns on Radarr's collection monitoring so new films are added when released. Below, **Suggested for you** ranks Radarr's recommendations by rating and by the genres the household favourites in Jellyfin. Anything can be hidden for good with Not interested.
- **Buttons explain what they'll do.** Hover over (or tab to) a button to see a tip; on a phone, press and hold. **Process all…** now counts only the files it would actually add: files that are already queued (with automatic processing they all are) aren't counted again, and when there's nothing left to add the button gives way to an "All N already queued" note.
- **The chapter-job estimate goes by hours of video**, not file count, so a run of long films after short episodes no longer reads as a slowdown.
- **A new interface layout.** The top bar is Overview, Review (with a count), Library, **Enhance**, Activity and **Settings** (formerly Manage), with a search box and a dry-run pill; the full dry-run notice stays on Review and the retention pages. Enhance gathers what was under Manage → Chapters into Progress, Files, Skip markers and English dubs tabs. Settings → Enhance is a set of collapsible feature cards with one-line summaries, switches and a save bar that stays on screen. One search page covers titles and what was said. On phones a bottom tab bar replaces the Menu toggle, with a More page for the rest, and Review cards keep Keep and Delete visible with the rest in a menu.
- **Overview leads with what needs you**: titles leaving soon (with Keep), the review queue, films with no English audio (Replace / Keep), failed chapter jobs, integrations that aren't responding and unfinished setup; and a Library care card with coverage bars and what's running.
- **Each title's page has an Enhancements panel**: per file (episodes grouped by season), its chapters, generated subtitles, the recap and preview Curatarr marked, skip markers it fixed, and its English-audio check.

- **Credits start when the talking stops.** A credits marker people are still talking in isn't credits: Intro Skipper's fingerprint matching can latch onto a recurring music cue and mark minutes of the episode (on one show, the last 7½ minutes of ten episodes, each exactly 447 s). The skip-marker check now finds the last line of dialogue inside each credits marker (ignoring theme lyrics heard in other episodes and a marked preview) and, when there's at least 20 s of it, moves the credits to start after it, or hides the marker when the talking runs to within 10 s of the end. Trims are listed on Review skip markers; Undo restores Intro Skipper's original. Episodes already checked are checked again (only the marker step); press Check skip markers to queue them.

## 0.2.0rc4 (2026-10-15)

- **English dubs.** For films made in another language (from Radarr), and English films whose file carries other languages, Curatarr samples each audio track and has Whisper identify its language (no transcription). It relabels tracks whose language tag is wrong or missing, makes a real English track the default when the default is clearly another language, and lists films with no English audio on a new English dubs page to Replace (blocklist in Radarr, delete, search again), Listen again or Keep. Options: *Replace films with no English audio automatically* and *Remove audio and subtitles in other languages* (an mkvmerge copy, verified before it replaces the file; MKV only), both off by default. A foreign film's chapter job waits briefly for its dub check so it's transcribed from the right track.
- **What Curatarr has done.** Chapter maintenance leads with chapters and subtitles added, recaps and previews marked and bad markers hidden, plus coverage bars splitting each total into what the library already had and what Curatarr added. The library card keeps only file counts.
- The estimated finish for chapter jobs uses the last 24 hours' pace (72 when there's too little to go on) instead of 3, so evenings of viewing and long films don't swing it.
- Fixed demo mode's worker failing every cycle on the movie skip-marker check (the demo Jellyfin had no answer for Intro Skipper's segments).
- Documentation: a new README with screenshots, step-by-step install guides for Linux, Docker and Windows, and docs/FEATURES.md, docs/API.md and docs/DEVELOPMENT.md.

- The Activity card's pause notice says why it paused (what was measured: CPU, GPU, who's watching, the target) and that jobs resume once there's room, rather than the old "continue when playback stops". When not paused, it leads with the current limit ("Up to 2 chapter jobs right now", or "No new chapter jobs right now").

- "Chapter jobs at once" goes up to 8 (was 4) and the field shows its range. With the adaptive limit it's only a ceiling; 4 had been a guard from when the number was fixed and every job meant GPU transcription.

- **Adaptive chapter jobs.** Instead of a fixed number, Curatarr adjusts how many chapter jobs run every worker cycle from what it measures: CPU use, GPU use (only while Jellyfin is transcoding, since direct play doesn't use it and otherwise it's Curatarr's own transcription), how many people are watching, and how many of those streams are transcoded. With nobody watching it aims to keep the machine under 85%, each viewer lowers that by 15 points and each transcode by another 15 (never below 35%). Below the target it adds a job, one a minute; above it, nothing new starts and running jobs finish; if someone is watching and the machine stays well over the target for 30 seconds, running jobs are suspended for at least two minutes and resume once there's room. "Chapter jobs at once" is now the ceiling, and "Make room for people watching" (formerly "Pause chapter work while someone is watching") turns the playback part on or off. The Activity card says what it measured and decided.

- The episode check (does the transcript fit the episode's own summary; is the default audio English) is now **off by default**: Chapter settings → "Check episodes against their summaries". It found real mix-ups, but with vague summaries it also flagged episodes that were fine, and speech recognition mislabelled the language of music-heavy audio. While off, skip-marker checks don't run it, and the list, the To do count, the episode notice and `/api/v1/identity-flags` stay empty.

- Fixed Possible wrong episodes failing (Internal Server Error) after a flag was cleared: a cleared flag can be stored as JSON null, which still passed the "has a flag" filter.
- Chapter maintenance's "Queued or running" counts chapter jobs only (now "Chapter jobs queued or running"); skip-marker checks, subtitle checks and scans aren't included, matching the estimated finish.

- **Check skip markers** no longer hangs and fails with "database is locked". The page used to mark thousands of episodes queued in one long write while the worker was writing too; now it just leaves a request, and the worker queues them on its next cycle in batches of 500, each committed at once.

- Stricter wrong-episode checks. A flag still means the transcript fits another episode's summary 4x better than its own (reliable: the file isn't that episode), but it now records whether *which* episode is certain (the best match well clear of the runner-up); uncertain ones say so. A file only counts as positively confirmed as its own episode when its own summary is the clear best match, not merely when it isn't flagged: Wonder Woman season 1 turned out shifted by one, with each file nearly fitting. Recaps and previews are left out of the scoring, since they're clips of other episodes. Earlier checks are redone (dismissed and audio flags are kept); press Check skip markers to queue them.

- Fixed Chapter maintenance's Activity card failing (Internal Server Error) when a skip-marker check finished between two of its queries.
- The transcript-linking pass no longer holds the database's write lock while it reads files on the network share, which made Jellyfin's webhook time out ("database is locked").

- Search covers every Smart Chapters transcript, not just ones made since transcripts were linked to their files: a background pass (20 files per worker cycle) works out each older file's transcript and links it.
- A wrong-episode flag is no longer dropped when the same file's path is written differently (discovery and Sonarr use different forms); it's compared by file name.

- **Search what was said** (Library → Search what was said, and `GET /api/v1/transcripts/search?q=…` with the read-only API key): find an episode or film by a line or what's talked about in it, across every transcript Smart Chapters has made. An exact phrase ranks first, then windows of three lines holding most of the words; each result shows the moment's lines and timestamp. Household accounts can use it too. Words are matched by rough stem ("frying" finds "fry", "tribes" finds "tribe"). Transcripts are held in memory and refreshed every five minutes; a search over 1,445 transcripts takes milliseconds for distinctive words.

- Wrong-episode flags are found through the file's own part rather than the identity stored on its chapter state, which can point at one discovery has since replaced; such flags were missing from the list and the API.

- Skip-marker checks no longer slow chapter jobs. Checking an episode with no saved transcript means transcribing its opening and ending, which takes the GPU; alongside a chapter backlog it had doubled the time per chapter job (about 5 to 10 minutes) and cut throughput from ~40 files an hour to ~12. While chapter jobs are waiting, only checks that need no transcription run (episodes Smart Chapters has transcribed, plus checks asked for from an episode's page); the rest wait until the backlog is done.

- `GET /api/v1/identity-flags` (read-only, API key): wrong-episode flags with the Sonarr series, the episode the file is filed as and the one it fits, and whether that one's own file is confirmed (so the flagged file is a duplicate) or flagged the other way (the two were swapped). A companion tool can use it to offer the fix in Sonarr. A flag on a file that has since moved or been replaced no longer shows.

- **Make English the default**: an episode flagged because its default audio isn't English, but which has an English track, gets a button that makes that track the default in place (mkvpropedit, no re-encode) and checks it read back. Curatarr's chapters and subtitles from the foreign track are queued to be redone. Transcripts of a track other than the first now have their own cache key, so the new default track isn't served the old track's transcript.

- **Possible wrong episodes.** The skip-marker check also checks that an episode with a full transcript is the episode it's filed as: its transcript is scored against every title and summary in its season from Sonarr (rare words count most), and it's flagged only when another episode fits at least 4x better than its own. It also flags a default audio track that isn't English (from the transcript's language), noting whether an English track exists. Flags show as "Possible wrong episodes" in Chapter maintenance's To do card, on the episode's page, and on a list with what was said beside both summaries, each with Dismiss. On 278 transcribed episodes this flagged 10, all real: 9 misfiled or mislabelled episodes (The Simpsons S14E21 is "Brake My Wife, Please"; Good Eats season 11 file names disagree with Sonarr) and one Japanese default audio track.

- **Movies keep only their credits marker** (Chapter settings, on by default). Intro Skipper had marked 978 movie "recaps" and a few "intros" from opening chapter names like "Chapter 1"; turning on Skip Recap made them show at the start of movies. The worker hides them (25 movies per cycle, outside the job queue so chapter jobs aren't held up), each listed on Review skip markers with Undo. Credits stay, for Skip Credits and Next.

- **Review skip markers** (Manage → Chapter maintenance → Review skip markers): every recap and preview Curatarr marked and every Intro Skipper marker it hid, newest first, filterable, each linked to the episode in Jellyfin with the span and the reason. **Undo** removes a recap or preview (and its "Previously On" chapter) or restores a hidden marker in Intro Skipper; an undone recap or preview isn't marked again unless the episode is checked again from its page. Recaps and previews Intro Skipper had guessed and Curatarr replaced or removed are listed too.

- A job's lease no longer stops renewing after one "database is locked" (SQLite has one writer; skip-marker checks added writes). It tries again on the next beat, logging a one-line warning instead of a traceback.

- Recap ends no longer come from the local model. Tested on episodes not used to tune it (The Last Man on Earth), the model pushed every montage recap about 30 seconds into the new episode, and confirmed its own choice; ending at the last clip quoted from earlier episodes never ran long (13 recaps, 0 into the episode). Recaps with a series closing line are unchanged. A preview end the model picks is capped at 45 seconds after "next time on", so it can't run into a final scene.

- Fixed recap and preview ends running long (Battlestar Galactica S01E03 was marked to 3:06 instead of about 1:05): a line under five words no longer counts as quoted from another episode (common phrases match by chance), the quoted clips must form a run with no gap over 30 seconds, the model may only extend 30 seconds past the last clip, and a line's end is when its words stop (speech recognition had stretched "I'm fine. I'm just..." over two minutes of music).
- Skip-marker checks use saved scene changes only; detecting them for a whole episode took several minutes per check.

- **Skip markers.** The recap check is now a skip-marker check per episode (Chapter maintenance: **Check skip markers**; an episode's page shows what was found and has its own button, which goes ahead of any backlog):
  - **Previews.** A "next time on" preview is found like a recap: announced by "Stay tuned for scenes from our next episode", "Next time on…", "Next week on…", "On the next episode of…" or "Next episode:" in the last six minutes. It ends at the last clip quoted in the next episode, or where the local model says the preview stops (before a voted-out player's final words, say), or at the end of the file. It's marked as Intro Skipper's Preview segment.
  - **Intro Skipper's credits** are hidden (only hidden; Intro Skipper can restore them) when plainly wrong: under 45 s and over a minute before another credits marker (an 11-second music match under Silo's finale, real credits two minutes later); in the first quarter of the runtime; under a minute with minutes of dialogue after it; or mostly dialogue (not theme lyrics) with other credits after it. Each episode lists what was hidden and why.
  - **Intro Skipper's intros** taken from chapter names or an old analysis are hidden when they're mostly dialogue no other episode has (theme lyrics repeat every week; dialogue doesn't), like IT: Welcome to Derry S01E02's intro, 90 seconds late because the release's "Intro" chapter was.
  - Recap and preview detection use only phrases a sample of 1,095 transcripts showed to be reliable ("Previously on…", "Last week on…", "Next time on…"); bare "previously", "next week" or "last time" turn up in ordinary dialogue. An end the local model picks is only used if the model also agrees the span is a recap or preview.
  - **Guessed recaps on episodes without one are hidden.** When an episode has no "previously on" (or its series never has one), a recap Intro Skipper guessed is a cold open, so it's hidden.
  - Transcription stays minimal: saved transcripts are reused, otherwise only the opening, the last six minutes, or the minute or two around a suspect marker are transcribed.

- **Find recaps** only shows when some unchecked episodes aren't already queued; it stayed up the whole time a check was running, as if something needed attention. The "Episodes to check for recaps" count says how many are queued.

- Recap checks run back to back in a single job slot, like scans. Queued ahead of chapter jobs, a "Find recaps" backlog had taken every slot and stopped chapter writing, which also pushed the estimated finish further out; and since most checks finish in milliseconds (a series without recaps is skipped), one-per-cycle scheduling left the slots idle and the card saying "Nothing running right now". The Activity card now shows the latest recap check and how many are left.

- Restarting the worker (every install) no longer stalls chapter jobs for up to ten minutes: jobs the previous worker left running are requeued at startup instead of waiting for their claims to expire.

- **Recaps.** Smart Chapters finds an episode's "previously on" recap from its transcript and marks it twice: as a first chapter named "Previously On", and as a recap segment in Intro Skipper (when installed), so Jellyfin's Skip Recap button skips exactly the recap. A recap is only marked when the episode says "Previously on…" or "Last time on…" in its first minute, and its end must be clear:
  - Narrated recaps end with the same line every week ("…12 are left. Who will be voted out tonight?"). Curatarr learns that line from the series' other episodes (a whole sentence said once, early, at about the same point each week).
  - Otherwise the recap is anchored on the last clip quoted from the previous episodes (ignoring their "next time on" previews), and the local model picks the narrator's closing line among the few after it.
  - When neither applies nothing is marked, since a wrong recap skips part of the episode.

  Curatarr's recap replaces any recap Intro Skipper guessed for that episode (usually a cold open); it's added as a user segment, which Intro Skipper's analysis leaves alone. Chapter maintenance has **Find recaps** for episodes not yet checked: saved transcripts are reused, and episodes without one (for example ones that came with their own chapters) get only their first five minutes transcribed. A series whose first four checked episodes never open with a recap is skipped. New episodes are checked automatically after their other jobs, and once a series' closing line is learned, episodes that missed it are checked again. Episodes with their own chapters keep them; only Curatarr's chapters get "Previously On" added.

- Fixed: the chapter-jobs progress bar stayed empty. Its width was an inline style, which the page's Content-Security-Policy blocks; it's now a native `<progress>` styled for the theme.

- Fixed: queued subtitle jobs waiting on an import showed "Waiting until …: Show · S01E01 —" with no reason; the card read the chapter error instead of the subtitle one. Retries after a failure now say "Retrying".

- Chapter maintenance splits its numbers into **To do** (needing chapters or subtitles, queued, not scanned, redo with Smart Chapters, failed — highlighted, with a check mark at zero, and the action buttons alongside) and **Your library** (files, scanned, already had chapters or subtitles, added by Curatarr, too short, not MKV). The sentence repeating some of those counts is gone.

- Chapter maintenance's Activity card shows a progress bar and estimated finish for queued chapter jobs: how many are done since the oldest waiting job was queued, the recent pace (files an hour over the last 3 hours, or 24 when that's too few), and roughly when the queue will be empty. Quick subtitle checks and scans aren't counted. It updates live with the rest of the card.

- Smart Chapters no longer gives up on episodes with no scene changes or speech pauses to choose from (common in older shows with a continuous score). Those chapters are evenly spaced and still get real names from the transcript, instead of falling back to "Chapter 1, 2, 3". A model that refuses every boundary it's offered still falls back.

- Scene detection retries with software decoding when hardware decoding fails, which happened when Ollama's model filled the GPU ("Scene detection failed: Conversion failed!").

- Smart Chapters no longer falls back to Navigation chapters when faster-whisper isn't installed. That's a setup problem, not something about the file, so jobs in Smart libraries now wait, and Chapter maintenance says "Smart Chapters is stopped" with the reinstall command. (A redeploy without `EXTRAS` had quietly written Navigation chapters to hundreds of files.) Files with a saved transcript still get Smart Chapters.

- `scripts/install.sh` remembers its optional features in `$PREFIX/extras` and, the first time, detects them from the running install, so upgrading without repeating `EXTRAS` keeps Smart Chapters transcription. It says which features it's installing. Pass `EXTRAS=` (empty) to drop them.

- Chapter maintenance's stat cards were nine boxes in a fixed 4-column grid, leaving the last row mostly empty. Replaced with a single compact card that packs the numbers tightly regardless of how many there are.

- Chapter maintenance now shows "Needing subtitles" alongside "Needing chapters" — files never checked for subtitles, or whose check failed, weren't counted anywhere on the page before.

- Chapter maintenance's Activity card updates itself every 5 seconds instead of needing a manual refresh, and no longer says "Nothing running right now" while it's actually racing through subtitle existence checks (each finishes in under a second, too fast for the old "running" indicator to catch) — it now shows the file just checked, and a "Last N subtitle checks" list. Opening "Last N finished" or "Last N subtitle checks" stays open across refreshes instead of closing on the next update.

- Large counts on Chapter maintenance (files needing chapters, queued jobs, and the rest) now show thousands separators (e.g. "2,857") instead of running digits together.

- A read-only API key (Manage → Integrations → API key) lets other tools, such as a home dashboard, read `/api/v1/` status and history without signing in. It is shown once and stored only as a hash. `/api/v1/history` now includes each action's title, library, Jellyfin item ID, and links to Curatarr's pages, and filters by action type with `type=` and `exclude=`.

- Times are shown in your own time zone (from the browser) instead of UTC, everywhere: chapter activity, Overview, History, Review, Settings, and title pages. Hover a time to see its zone. Without JavaScript the UTC time still shows.

- The worker no longer exits when the database stays locked for more than 30 seconds (it did six times one night, abandoning the chapter jobs it was running). It logs a warning and tries the cycle again 15 seconds later.

- Smart Chapters no longer fall back to Navigation chapters when the GPU is busy. Transcription and Ollama now take turns on the GPU: before a transcription starts, Curatarr waits for running Ollama requests and asks Ollama to unload its model. A failed Ollama request is retried, and a job whose requests still fail waits 15 minutes and tries again; only the third attempt settles for Navigation chapters. Chapter maintenance has **Redo with Smart Chapters** for files that got Navigation chapters in a Smart library, including files waiting only for their subtitle job. Queued jobs now run quickest first: subtitles (which reuse the saved transcript), then redos, then automatic jobs, then the backlog you queued.

- Jellyfin sends a playback-progress notification every few seconds while something is playing. These were stored and processed as favorite changes — about 4,000 rows a day on a single viewer — and are now acknowledged and dropped without showing as a webhook problem. Actual favorite toggles are unaffected.

- Every title Curatarr shows links to the same item in Jellyfin: an "Open in Jellyfin" button on title and chapter pages, and a small Jellyfin link beside titles in Library, Review, Shows by size, Overview, History, cleanup previews, and Chapter maintenance (episodes link to the episode). When Curatarr reaches Jellyfin over localhost, links use the host the page was opened on, so they work from other devices.

- Optional generated English subtitles from the Smart Chapters transcript (Chapter settings → Subtitles, per library). They are written as `<video>.en.Curatarr.srt` only when a file has no English subtitles inside it or beside it, never over another file, and removable from the file's page. Chapter maintenance can queue every file that is missing them. Transcripts now survive adding chapters to a file, and one transcription runs at a time, so jobs no longer fall back to slow CPU transcription when the GPU is full (migration f1b6d2e8c047).

- Chapter generation pauses while anything is playing in Jellyfin (on by default; Chapter settings → This server). Running jobs are suspended where they are and resume when playback stops; no new jobs start. Chapter maintenance shows the pause, what each job is working on, what is queued, and the last files finished.

- Optional chapter generation (Manage → Chapters). Long movies and episodes without chapters get them after import: Navigation Chapters (about every 7 minutes, aligned to scene changes) or Smart Chapters (local faster-whisper transcript plus an Ollama model choose the boundaries and name them), with fixed intervals as the last fallback. MKV files are edited in place with mkvpropedit, with no re-encoding, then verified, and only that item is refreshed in Jellyfin. Existing chapters are preserved, and Curatarr removes or regenerates only chapters it wrote. Enabling it never sweeps the existing library; Chapter maintenance scans, shows counts, and processes what you confirm. Each file has a preview page. Install with `EXTRAS=chapters-gpu` (or `chapters`) for Smart Chapters. Discovery now also records each file's path from Sonarr/Radarr (migration e7c3a9f15d42).

- The light/dark theme button is now a sun icon in dark theme and a moon icon in light theme, with a "Switch to … theme" tooltip and label.

- Shows by size has "Reset all unwatched shows…" (administrators only). Its confirmation page lists every show nobody has ever started that would be reset, with the files and space removed, and the unwatched shows it skips and why: daily shows, Never Purge, a cleanup already running, already at the minimum, and shows added in the last 30 days (adjustable). It warns separately when any affected library is not in dry run. Confirming requires typing the exact phrase (e.g. "reset 143 shows"), and a list that changed since the page was opened is refused. Each show is then reset by the worker with the usual checks.

## 0.2.0rc3 (2026-10-09)

- Document Docker Desktop installation and upgrades on Windows. Keep shell entrypoints in LF format when cloned on Windows.
- Accept Windows drive and UNC paths in free-space rules, and match Sonarr/Radarr disk records across slash and letter-case differences. An unreported disk still cannot trigger free-space cleanup.

## 0.2.0rc2 (2026-10-09)

- Fix native upgrades failing at database migration: the installer now makes the staged release directory accessible to the `curatarr` service user. The failed `rc1` upgrade rolled back to the previous running version.

## 0.2.0rc1 (2026-10-09)

- Refreshed the interface with grouped navigation, light and dark themes, a browsable title library, compact review cards, clearer policy sections, and a dedicated Operations page. Deletion approval now has a confirmation page. Administrators can allowlist non-admin Jellyfin household users for browsing and Keep/Snooze/Never Purge decisions; all admin routes and actions enforce the role server-side.

- New "Shows by size" page (navigation bar): every TV show on disk, largest first, with what Reset to minimum would free, last watched and by whom, a library filter, totals, and a Reset… button that opens the confirmation page. Daily shows are flagged on this page and on the confirmation page, because a reset keeps none of their episodes and Curatarr never refills daily shows.

- Title page actions are grouped in an Actions panel, one row per action with its description beside the button, instead of help text trailing after the button. Reset to minimum opens a confirmation page that lists what is deleted and kept, with Cancel and a red confirm button.

- Reset to minimum and the Review queue's Delete no longer run the deletions inside the web request: they approve the cleanup and the worker carries it out within a cycle (about 15 seconds). A long show (six seasons of I Love Lucy) outlasted gunicorn's 30-second request timeout, the page showed Internal Server Error, and the reset stopped after one file. An interrupted deletion is still reconciled against Sonarr and marked blocked rather than repeated.

- Works with Jellyfin 12.2: looking up one Jellyfin item now uses the item list (`/Items?Ids=`) because 12.2 rejects `GET /Items/{id}` from an API key with no user ("Guid can't be empty"). Before this fix every deletion check failed with "External integration cannot be verified", and poster badge updates could not read items.

- Reset to minimum now works on any show, including ones Sonarr has unmonitored (for example by a nightly job that unmonitors ended, complete shows) and ones with an always-keep episode missing. A show Curatarr has reset or cleaned up is refilled when someone watches it even if Sonarr has it unmonitored: the request monitors the series in Sonarr first, since Sonarr ignores unmonitored series. Other unmonitored shows are still left alone. The reset button on the title page is now a clearly separate red button.

- Title pages for TV shows have "Reset to minimum": trims the show to its always-keep episodes as if nobody had watched it. It runs through the normal approved-deletion path with every check except the grace period and recent viewing, then unmonitors all seasons in Sonarr (keeping the always-keep episodes monitored) and records the reset so earlier viewing no longer requests seasons. Watching again after a reset works as usual. Dry run is respected. Requires `db upgrade` (migration `d2f6a8c41e93` adds `viewing_reset_at`).

- A show whose latest season viewers have watched (by the acquisition threshold) gets its next season whenever Sonarr lists it, no matter how long ago that viewing was; before, the next season was only requested within the recent-viewing window (90 days by default), so a season premiering a year later was missed. A show not continued although the next season was already out is still treated as abandoned.
- While viewers are on a season that is still airing (its latest episode aired in the last 30 days), Curatarr makes sure Sonarr monitors that season even if every episode so far is downloaded, so new episodes download when they air. Queued once per season.

- Withdrew the `curatarr-pilot` Sonarr tag rule added earlier the same day: shows added by a list get Curatarr's configured always-keep fill like any other show. Migration `a1e5d9c3b7f2` drops the `arr_tags` column again (`db upgrade`).

- When Curatarr requests a whole season (the rest of the season being watched, or the next season), it now also monitors that season in Sonarr. Sonarr monitors an episode it learns about later only when the season is monitored, so episodes announced after the request (common for a season still airing) were added unmonitored and never downloaded. Partial requests, such as the first episodes of Season 1, still leave the season alone.

- Discovery and watch-history reconciliation no longer miss movies that belong to a Jellyfin collection. Jellyfin collapsed collection members into the collection in library listings, which hid 849 of 979 movies in the owner's Movies library (and 92 of 199 Classic Movies) from tracking, sizes, and cleanup.
- Reloading Settings after generating a webhook token no longer replaces the token.

- The stored policy format is versioned (migration `c4e8a1f07d36`); a database with settings from a newer version is refused with a clear message instead of being reinterpreted.

- Cleanup preview (Retention → "Preview what free-space cleanup would pick"): pretend free space is at a given level and see, per disk, the titles that would be picked in order with sizes and a running total, using the same rules and live queue as the worker. Nothing is changed.

- Settings shows the last webhook delivery (what it was, who, and whether it matched a title), the total received, and the last rejected or ignored delivery with the reason. Notification types Curatarr does not use are acknowledged and recorded as ignored instead of rejected.

- Title pages have "Request now", which applies the always-keep and season-ahead rules to one show immediately and sends the result to Sonarr, plus Keep/Snooze/Never Purge actions and an admin deletion confirmation link for a title in Review or Leaving Soon.

- Jellyfin libraries that are not TV or movies (e.g. collections, mixed libraries) are listed on Overview as not managed instead of showing as empty 0 TB libraries, and are left out of rule scopes, the dry-run banner, and library counts.

- Download requests explain themselves, e.g. "Alex finished S01E01 of XYZ, so Curatarr is searching for Season 2." Overview lists recent requests under "Downloads requested", with their status.

- Every reconciliation now requests missing always-keep episodes (new setting "Download always-keep episodes that are missing", on by default) and catches up the next season for shows watched in the last 90 days, skipping shows Sonarr has unmonitored and daily shows, with at most 5 new searches per run. Requires `db upgrade` (adds `arr_monitored` and `series_type`).

- Size limits are entered in MB, GB, or TB (TB by default) instead of bytes, and every size in the interface uses the same units (binary, matching Sonarr, Radarr, Jellyfin, and df).

- TV cleanup unmonitors each trimmed episode in Sonarr just before deleting its file. Previously the episodes stayed monitored, so Sonarr's missing-episode search would have downloaded them straight back (Sonarr's own "unmonitor deleted episodes" does not apply to API deletions and is off here).

- Library-size limits, free-space enforcement, and dry run can be set as global defaults. The dry-run banner states exactly which libraries are in dry run and which can delete, and explains that dry run rehearses everything but never asks Sonarr/Radarr to delete.

- Libraries on the same disk share one free-space selection, so four libraries on one NAS no longer each pick enough titles to cover the whole shortfall.

- Disk-pressure checks no longer fall back to the `/` record for other paths. Sonarr/Radarr omit network mounts, so a NAS library was being measured against the local drive. When the arr apps report no matching disk, free space is measured directly if the path is visible to Curatarr.

- Discovery records each file's acquisition time from Sonarr/Radarr `dateAdded` instead of the discovery time, which had made an entire existing library look newly acquired. Existing installs are corrected at the next discovery.

- Cleanup is driven by free space. Unwatched titles are no longer cleanup candidates on their own (new per-library switch `inactivity_cleanup`, off by default). Low free space selects only enough to return to the low threshold, with a Leaving Soon notice (14 days by default) before removal. Critical free space removes without a notice. Dry run still gates all removal.

- The grouped top navigation highlights the section being viewed, including sub-pages under Library, Activity, and Manage.
- The global rules page shows real values instead of "Built-in default" placeholders and saves only values that differ from the built-in defaults. Blank options remain only where they mean something: the media-type-specific purge strategy and rule review modes that follow the main review mode. Library pages read "Inherit (value)".
- Policy choices use plain labels: "Always keep for each show" offers "First N episodes of Season 1", "All of Season 1", and "Entire series (never trimmed)"; review modes, expiry, strategies, and Yes/No read as words.
- Rule pages name what a blank field resolves to: "Built-in default (value)" on global defaults, which have nothing to inherit from, and "Inherit global default (value)" or "Inherit built-in default (value)" on a library.
- Acquisition ignores episodes that exist only in Jellyfin. Split or differently numbered episodes Sonarr does not track looked missing and triggered season searches that re-downloaded seasons already present (seen live with Tires S2).
- Acquisition actions record which episodes were actually switched to monitored (`newly_monitored`). Episodes Sonarr already monitored are no longer implied as changes.
- Overview shows a live reconciliation banner (queued, running with elapsed time, failed with the reason, interrupted, or last finished with counts) and refreshes itself while work is queued or running. Health reports the worker as busy during a long reconciliation instead of offline.
- Discover and Reconcile now queue work for the background worker instead of running inside the web request. A real library's discovery (about 45 seconds) exceeded the web worker's 30-second timeout and returned Internal Server Error. Overview shows reconciliation state and the last finish time.
- Jellyfin Webhook plugin support: completion via PlaybackStop/PlayedToCompletion, marking watched and favorites via UserDataSaved, string values from templates, dashed GUIDs, and bodies not labelled as JSON. Settings shows step-by-step plugin setup with a ready-made template.
- Jellyfin API keys are sent in the `Authorization: MediaBrowser ... Token="..."` header. Jellyfin 12.1 rejects the bare `X-Emby-Token` header with 401, so saving a Jellyfin key failed with "could not be reached".
- Worker: heartbeat recorded every cycle, reconciliation waits for API keys during first-run setup, failed reconciliation retries after 5 minutes instead of every 15 seconds, and integrations without a key report "unconfigured".
- Native installer (`scripts/install.sh`, `scripts/uninstall.sh`) and `docs/INSTALL.md`. Installed copies keep code, configuration, and data outside the source checkout.
- Packaging fix: migrations moved into the package (`curatarr/migrations`) and templates, static files, and migrations are declared as package data, so installed copies run without the source tree. The Docker image now runs the installed package as a non-root user.
- Repository hygiene test for publishable tracked files.
- Review queue shows library, media type, proposed action, last watcher, acquisition date, and meaningful-watch state.
- Sign-in with Jellyfin accounts. Administrator access is available by default, while non-admin household users require an explicit allowlist entry. `CURATARR_ALLOW_UNAUTHENTICATED=true` remains for deployments behind an authenticating proxy. New optional `CURATARR_JELLYFIN_URL`.
- First-run setup checklist; Overview shows scheduled deletions and recent cleanup.
- Acquisition and Retention rule pages with global defaults and per-library scopes. Policy saves now merge with stored values instead of replacing them.
- Structured JSON operational logs, `CURATARR_LOG_LEVEL`, durable metric counters, `/api/v1/metrics`, and a dedicated Operations page. Requires `flask --app curatarr db upgrade` (adds `metric_counters`).
- Tests keep instance data in temporary directories.

## 0.1.0 (2026-10-04)

First tagged development release. Validated against demo and mocked integrations only; see IMPLEMENTATION_STATUS.md before connecting real services.

- Initial Flask application, database migration, integration clients, event ingestion, policy engine, review queue, guarded dry-run deletion, and worker.
- Per-rule automatic review modes for inactivity and quota cleanup.
- Quota cleanup continues to the low-water target instead of stopping at high water.
- Late playback rescues expiring Leaving Soon notices; deferred approvals are retried by the worker.
- Demo Sonarr adapter serves episode inventory so demo TV deletions are fully validated.

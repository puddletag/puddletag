# Public-domain fixtures

Real audio files whose tags other programs wrote, for
`tests/unit/test_real_files.py`. Each one is cut down to its tags, byte for
byte, plus the first 4096 bytes of its audio. `make_fixtures.py` downloads
the sources, checks them against the hashes their sites publish, and cuts
them.

| Fixture | Recording | Source | License | Tags written by |
|---|---|---|---|---|
| `musopen-canon.m4a` | Chopin, Canon in F minor; Aya Higuchi (Musopen, 2015) | [archive.org/details/musopen-chopin](https://archive.org/details/musopen-chopin), the original upload | CC0 1.0, uploaded by Musopen (aaron@musopen.org) | X Lossless Decoder 20140504 |
| `musopen-canon.mp3` | the same | the same item, archive.org's MP3 | CC0 1.0 | archive.org (ID3v2.3 and ID3v1; LAME 3.99.5) |
| `musopen-canon.ogg` | the same | the same item, archive.org's Ogg Vorbis | CC0 1.0 | archive.org |
| `musopen-goldberg-aria.flac` | Bach, Goldberg Variations, Aria; Shelley Katz (Musopen Kickstarter, 2012) | [archive.org/details/MusopenCollectionAsFlac](https://archive.org/details/MusopenCollectionAsFlac) | public domain: Musopen released its Kickstarter recordings into the public domain; this FLAC copy was encoded and tagged by the archive.org uploader | the uploader's tagger (libFLAC 1.2.1) |
| `marine-band-maple-leaf-rag.ogg` | Joplin, Maple Leaf Rag; United States Marine Band (1906) | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:1906_-_Scott_Joplin%27s_Maple_Leaf_Rag_(1899)_played_by_the_United_States_Marine_Band.ogg) | public domain: a US sound recording published before 1926, a work of the US Marine Corps, and a composition whose author died in 1917 | "Sony Ogg Vorbis 1.0 Final" |

How each format is cut:

- MP3: the ID3v2 tag, 4096 bytes of audio, and the 128-byte ID3v1 tag at the
  end.
- FLAC: the `fLaC` marker and every metadata block, then 4096 bytes of audio.
- Ogg: whole pages, up to and including the first page of audio.
- M4A: every atom before `mdat`, unchanged, then `mdat` with 4096 bytes of
  audio and its size field changed to match.

The MP3, FLAC and M4A files keep the length of the whole recording, which
those formats store in a header; an Ogg file's length comes from its last
page, so it's the length of the audio kept.

# Version 33 shortcuts and menus

`v33/shortcuts` and `v33/menus` are the default `shortcuts` and `menus` files
of puddletag 2.3.0, 2.4.0 and 2.5.0 (version 33), copied from `puddlestuff/data/`
of the source tree, without the spaces those files leave at the end of lines.
Every user of those releases has them in their config dir.
`puddlestuff/data/menus-33` and `shortcuts-33` are the same files, which
puddletag merges a user's copy against (`tests/unit/test_menus_merge.py`
checks it). `tests/ui/test_trash.py` writes them into the config dir
unchanged before the window is built, as an existing user's profile has them,
and checks that the File menu then offers Move to Trash;
`tests/ui/test_startup.py` and `tests/unit/test_menus_merge.py` write them
with synthetic hand edits.

# puddletag 2.5.0 profiles

`profile-2.5.0/` holds what puddletag 2.5.0 left in a user's folders:
each profile's `config/` is `~/.config/puddletag` and its `data/` is
`~/.local/share/puddletag`. `tests/ui/test_upgrade_from_2_5_0.py` starts
this version on copies of them. `make_2_5_0_profile.py` made them with
the real 2.5.0: Ubuntu 26.04's `puddletag 2.5.0-1` package (Python
3.14.3, PyQt5 5.15.11, Qt 5.15.18; image
`ubuntu@sha256:d66b366dac61b575bee2aef07e9c26e8070096fbe84a3d4d3eb0da069b5d76db`),
drawn offscreen in a throwaway container, for a synthetic user `tester`
whose home is `/home/tester`. 2.5.0 wrote every file through its own
windows and their OK buttons, except two hand edits: 2.5.0 has no window
for the `menus` and `shortcuts` files, so the script edits them as a text
editor would.

- `first-start/`: after 2.5.0's first start and quit, with its two
  default actions still in the INI format 2.5.0 shipped them in (its
  next start converts them to JSON).
- `customized/`: after that first start; the hand edits (Play taken out
  of the File-View's right-click menu and Refresh Selected put after
  Refresh on the toolbar, in `menus`; Extended Tags' key changed from
  Ctrl+E to Ctrl+Alt+E, in `shortcuts`); a start on a folder of three
  synthetic MP3s, in which:
  - Preferences: General (Subfolders, Show gridlines and Show row
    numbers unticked, the play command `synthetic-player --enqueue`,
    the language Default), Confirmations (both unticked), Mappings
    (VorbisComment `organization` shown as `publisher`), Playlist
    (Write extended info unticked, the other two ticked, the patterns
    `%title% (synthetic)` and `synthetic %album%.m3u`), Colours (the
    preview colour 255, 192, 203), Genres (Synthetic Genre), Tags
    (ID3v2.3, Remove ID3v1 tag, the artwork pattern `cover-synthetic`),
    Shortcuts (Ctrl+Shift+R for Refresh Selected, Play's Ctrl+P
    cleared), Tag Sources (the track pattern `%track%. %title%
    [synthetic]`, 55 and 65 %, the fields `title, artist`, brute force
    unticked), then OK;
  - the Autonumbering Wizard on the three files (start 3, padding 2,
    track separator and restart numbering ticked, counting on group
    change unticked), moved to 60, 70 and sized 530×310, then OK;
  - the action Synthetic Upper Title (Case conversion, UPPER CASE, on
    the title) made in the Actions window and given Ctrl+Shift+U with
    Assign Shortcut;
  - the Mass Tagging profile Synthetic Profile (pattern
    `%artist%/%album%/%track%. %title%`, 60 and 75 %, the field
    `title`, brute force and Update empty fields only ticked; Amazon,
    stopping when it finds nothing, for `album, artist`, then
    MusicBrainz);
  - in the Tag Sources window, synthetic keys in Amazon's preferences,
    Discogs' set to no cover, Small, `synthetic_discogs_id` and a
    synthetic API key, then Discogs.com picked with the fields `album,
    artist, year` and both check boxes ticked;
  - the Filesystem window moved to the bottom, Mass Tagging shown, the
    Title column 333 pixels wide, Comment hidden, the window not
    maximized; then quit;
  and a last start and quit.

Every value is synthetic. Two files hold the home folder, `/home/tester`:
`puddletag.conf` (the last folder, the actions' order) and
`actions/action_shortcuts` (the action's file); the test puts its own
home in their place, as the same account finds them after an upgrade.
Running the script again gives the same files, but for the Filesystem
window's header in `qt.conf`. git keeps no empty folders, so the ones
2.5.0 makes (`data/plugins`, `data/actions.bak`,
`first-start/config/masstagging`) aren't in the repository.

# MusicBrainz responses

Responses MusicBrainz served, which `tests/unit/test_musicbrainz.py`
serves back from a local web server (the `web_server` fixture in
`tests/conftest.py`). `record_musicbrainz.py` requests them as puddletag
does and cuts them down; the tests never run it.

`musicbrainz/release-<id>.xml` is
`https://musicbrainz.org/ws/2/release/<id>?inc=recordings+artist-credits+labels+isrcs+tags+ratings+artist-rels+recording-rels+release-rels+release-group-rels+url-rels+work-rels+recording-level-rels+work-level-rels`,
the request puddletag sends when a release is chosen in the Tag Sources
window:

| Release id | Release |
|---|---|
| `33eff102-8312-4be2-b3d9-5bd9957f0158` | A Putumayo Blend: Music From the Coffee Lands (Various Artists, 1997); MusicBrainz serves release `b8621ea1-acaf-46b5-b292-3a7c9eba9773`, which it was merged into |
| `6bb3793b-f991-378e-9bff-0bd3117f2298` | Abbey Road (The Beatles; the 1983 Japanese CD) |
| `70516629-7715-41bf-97e1-b7bf11254cb8` | Abbey's Road (Ada Montellanico feat. Giovanni Falzone, 2016) |
| `f0217095-5daf-4293-8f59-6ddec7187707` | 9 Symphonien (Beethoven; Herbert von Karajan, Berliner Philharmoniker; five CDs) |

`musicbrainz/search-abbey-road-the-beatles.xml` is
`https://musicbrainz.org/ws/2/release/?query=release:Abbey+Road%20AND%20artistname:The+Beatles&limit=2&offset=0`,
a search as puddletag sends it.
`musicbrainz/search-arid-the-beatles.xml` is
`https://musicbrainz.org/ws/2/release/?query=arid%3Ab10bbbfc-cf9e-42e0-be17-e2c3e1d2600d&limit=2&offset=0`,
a search for The Beatles' releases by their artist id, as **:a** sends
it.

License: MusicBrainz releases its core data under
[CC0](https://musicbrainz.org/doc/About/Data_License); the rest
(annotations, genres, ratings, tags and search scores) is CC BY-NC-SA
3.0, so the script removes it, along with the Cover Art Archive's
artwork flags and the relationships puddletag doesn't read (to URLs and
works). Where a test needs a rating or a score, it adds a synthetic
one.

# Discogs responses

Responses Discogs served, which `tests/unit/test_discogs.py` serves back
from a local web server (the `web_server` fixture in `tests/conftest.py`).
`record_discogs.py` requests them as puddletag does, with the personal
access token in the `DISCOGS_TOKEN` environment variable, and cuts them
down; the tests never run it.

`discogs/release-<id>.json` is `https://api.discogs.com/releases/<id>`, the
request puddletag sends for a release id typed in the Tag Sources window,
and `discogs/master-<id>.json` is `https://api.discogs.com/masters/<id>`,
the request for a master:

| File | Release |
|---|---|
| `master-96559.json` | Never Gonna Give You Up (Rick Astley), the master of its releases |
| `release-10102399.json` | The Beatles (The Beatles; a 2013 Spanish reissue on two CDs, with a data track) |
| `release-1257896.json` | Existence Dance Festival (compiled by Fiuzz; Spectral Records, Portugal, 2007) |
| `release-16106482.json` | Symphonic Variations - Scherzo Capriccioso - Legends (Dvořák; the Czech Philharmonic Orchestra, Sir Charles Mackerras; Supraphon, 2002), whose Legends are an index track of ten movements |
| `release-249504.json` | Never Gonna Give You Up (Rick Astley; RCA's 1987 UK 7" single) |
| `release-367511.json` | The Wall (Pink Floyd; a UK repress on two LPs, with no durations) |

License: Discogs' [API Terms of
Use](https://support.discogs.com/hc/en-us/articles/360009334593-API-Terms-of-Use)
make release data (titles, notes, dates, formats, track listings,
identifiers, credits) CC0, and images, marketplace data and user data
Restricted Data. So the script removes the images and their addresses, the
marketplace fields (`blocked_from_sale`, `estimated_weight`,
`lowest_price`, `num_for_sale`) and the community's data, along with the
links to videos, which puddletag doesn't read. Where a test needs a
marketplace field, it adds a synthetic one; cover images are always
synthetic.

# Mp3tag web source script

`mp3tag/iTunes#Spain.src` is jonaaa20's iTunes web source for Mp3tag,
version 0.2 ("Update 14 Release 3", by pone, JonaaaBR and amine), byte for
byte (CR LF line endings) from
[github.com/jonaaa20/itunes-web-sources](https://github.com/jonaaa20/itunes-web-sources/blob/598812c26e88924e8bf3c72fe57d7ddd9b196f76/v0.2/iTunes%23Spain.src);
`make_fixtures.py` downloads it and checks it against GitHub's hash. It is
under the Apache License 2.0: `mp3tag/LICENSE` is that repository's license.
`tests/unit/test_mp3tag_sources.py` installs a copy with its iTunes address
replaced by the local web server's and serves it synthetic answers in the
iTunes Search API's layout; nothing from iTunes is recorded.

# AcoustID responses

`acoustid/lookup-canon.json` is what `http://api.acoustid.org/v2/lookup`
answered to the request puddletag sends (`meta=releases recordings tracks`)
for the Musopen Canon in F minor above, fingerprinted whole by fpcalc.
`tests/unit/test_acoustid.py` serves it back from a local web server, and
every other reply there is synthetic, in its shape. `record_acoustid.py`
requests it; the tests never run it.

AcoustID's data comes from [acoustid.org](https://acoustid.org) and is licensed
under the [Creative Commons Attribution-ShareAlike 3.0 Unported
License](https://creativecommons.org/licenses/by-sa/3.0/), but for the
MusicBrainz-AcoustID mapping, which is CC0 1.0
([acoustid.org/license](https://acoustid.org/license)). The file keeps the reply's
data unchanged, sorted and indented, under that license: anything derived
from it must carry the same one.

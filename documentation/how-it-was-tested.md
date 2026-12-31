# How it was tested

## Devices

| Device | What it is | How it was tested |
|---|---|---|
| NAD C368 with the MDC2 BluOS-D module | an amplifier with a built-in BluOS module (inputs and standby are handled by the amplifier) | everything, live: playback, browsing, search, queue, playlists, presets, grouping, moving playback, backup and restore, the amplifier power and speaker switches, favourites, the cover size limit, the import of playlists |
| Bluesound Pulse Mini 2i | a wireless speaker | everything, live, including grouping with the NAD, moving playback, restoring a playlist, muting a group, the volume and mute of a secondary player, and favourites shared with the NAD |
| Bluesound NODE | a standalone streamer | used for real on a daily basis in a second home, and kept up to date with the releases: not tested as thoroughly as the owner's own devices above, but constantly checked in real life |

All three run the same BluOS firmware family (4.18). The live tests used Home Assistant 2026.10, 2026.11 and 2026.12,
most recently 2026.12.4 on Home Assistant OS 19.0. Players of other models or firmware may behave differently: please report what you find.

## Automated tests

More than 650 automated tests run with `pytest-homeassistant-custom-component`, against a **simulated player**
(no real device is needed), on **Home Assistant 2025.6** (the oldest supported version) and on the latest one
that the test plugin supports (2026.10.4 at the end of December 2026; newer versions are checked live), for every change. They cover the client, the setup and the options, the media player entity and
the media browser, the data and commands of the sidebar player and the cards, the search (with typos), the
playlist and favourites backup and restore, the import of playlists, renaming and deleting a playlist (against a
simulated player that keeps playlists), the cover check, the amplifier switches (against a small simulated
amplifier), the services (play a genre, a playlist or a preset, clear the history, mute, announce), the mute switch and the
clear queue button, the status attributes, the cards' scripts (they must parse and use services and texts that exist),
and that every translation has the same keys.

```
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

## Live checks of the newer features

These were tried on the real players, with nothing playing (or with the amplifier muted) and everything put back
afterwards:

- **Cover size**: more than forty test files with covers of different sizes, dimensions and formats, to find the
  limit the player has (600 KiB) and what it does with a damaged picture; the check of the covers of a whole library
  (about 1,900 albums) and its sensor.
- **Amplifier**: switching it on and off (about six seconds to switch on), the player staying reachable in
  standby, and the speaker outputs, checked against what the amplifier itself answers.
- **Mute switch**: the Mute switch of a player flipped with one tap from a dashboard tile on the Pulse mini 2i,
  and put back.
- **Clear queue button**: pressed from a dashboard tile on the Pulse mini 2i with a queue loaded.
- **Play button card**: the editor (the lists of genres, presets and playlists, the options), the three layouts and
  a preset button, tried by hand on a dashboard.
- **Volume, inputs and power of another entity**: a standalone streamer (NODE) feeding an Onkyo amplifier, both in the
  dev Home Assistant, with the amplifier chosen in the options. Read only: the panel and the cards receive the
  amplifier's inputs and power, and the volume shows as fixed while the amplifier is off. The commands sent to the
  amplifier (volume, input, power) were covered by automated tests only, not tried on the real amplifier.
- **Announcement** (`bluos_companion.announce`): a three second tone as an MP3 played on the NAD while it played a
  track of its queue, at a lower volume. The track came back at the same place and the volume was put back (a WAV
  file did not start). It took about six seconds. A spoken text (Google Translate text to speech, through
  `media-source://tts/...`) was announced the same way and the track came back at the same second. Also announced without a `volume` (the
  sound at the volume of the music) and while the music was paused: it stayed paused at the same second. A second or
  so of the next track can be heard between the end of the sound and the return of the track. The chime before a spoken text was tried too (the chime, the text, then
  the track at the same second). Also tried with the NAD and the Pulse: both playing in a group (the announcement
  plays on both, whichever one is targeted), then apart: one playing and the other stopped (only the targeted player
  speaks), one paused, both playing different things (a track of the queue and a radio station, which came back
  as it was), and with a volume in a group. A preset came back as a preset, and an amplifier input (Phono) and an input of the player
  (Bluetooth) were selected again afterwards. Not tried with a stereo pair, which the household does not have.
- **Grid of playlists and favourite albums** (presets card with `content`): the lists read on the NAD (playlists with
  their covers, favourite albums with theirs), then the presets, the playlists and the favourite albums grids and the
  `max_items` option tried by hand on a dashboard (tiles, tap to play).
- **Back button and settings of the device** (panel): the settings from the More menu, the back button with a dashboard
  and an icon, the long press on the button and the reset, tried by hand on a computer and on an iPhone. The settings
  survived a restart of Safari and a restart of the Home Assistant app.
- **Back button of the browser** (panel): going back and forward through the pages of the panel (artist, album, genre, search) with the buttons of the browser on a computer, and leaving the panel from its first page.
- **Header actions and full screen player when idle** (panel): the Search, Assist and back buttons on a computer, a
  tablet and an iPhone (the three dots menu on the phone), the Assist switch of the device settings, and the idle
  delay: it waits while the search field has the cursor and while a dialog is open, and opens the full screen player
  after the delay while something plays.
- **Card picker previews**: the three cards shown live in the "Add card" dialog of the dashboard editor, on a
  Home Assistant that also has players of other integrations.
- **Groups**: muting a whole group from each of its members, and the own volume and mute of a secondary player.
- **Favourites**: adding and removing an album, an artist and a song, the players sharing them, the backup, and the
  restore (including a favourite the library does not have); adding and removing a favourite by hand in the sidebar
  player, from an album page and from the title of the playing track.
- **Sidebar player**: the home button of the breadcrumb, used by hand several levels deep.
- **Sidebar player on a phone**: the compact bar, the volume strip, the More menu, the full screen view with its blurred cover (light and dark covers), tried by hand in a narrowed browser window; the safe areas of an iPhone still need a look on the phone itself.
- **Sidebar player, full screen view**: the queue inside it (shuffle, repeat, playing a track, the covers staying still while the state updates), the favourite heart and the menu of the playing track, and the input and sleep timer popup, tried by hand on a phone and a tablet.
- **Actions on the page of an artist, a composer and a genre**: Play all and Shuffle as buttons with the rest behind the three dots, as on an album, on the NAD with a browser. The artist page used to show "Add last" twice because the player types its "Play all" as an add at the end (now shown as Play now). The player has no menu for a composer, so the panel builds Play now, Shuffle and Add last from the name: the add at the end and the shuffled play of a composer with three songs were sent to the NAD and the queue held exactly those three songs. Adding a whole artist, composer or genre to a playlist is not offered, on purpose.
- **Close button of the full screen player**: moved to the right so that the kiosk button of the Home Assistant app can sit top left, tried by hand on an iPad in kiosk mode.
- **Browsing the library in the sidebar player**: the lists of artists, albums, songs, composers and genres as flat rows with the letters, the A-Z index (touch and mouse, a library of about 17,000 songs), the sorts of the albums (year, decade, artist...), the landing pages of an artist and a genre, the album page, the item menu with Info, the home screen, and the covers at their size, tried by hand on a phone, a tablet and a desktop.
- **Technical info**: the Info of tracks of the library (CD, high resolution and lossy files), playing or not, from the lists, the search results and the queue, tried by hand on a desktop and on a phone, with the details compared with the ones of the BluOS app.
- **Playlists**: playing tracks of saved playlists (first and later pages, a playlist with 250 entries the player cannot find), tried by hand on the amplifier.
- **Editing the queue and the playlists**: the edit mode of the queue (drag and drop, remove) and of a saved playlist
  (reorder, remove, save), tried by hand on a desktop and on a phone; a playlist of 541 tracks (many of them repeated)
  was rebuilt from its backup in its order, and so was a playlist of 12 tracks, each checked track by track against
  the backup. Reading a long playlist can take a while: the page keeps loading instead of starting over.
- **Add to playlist**: adding a track, a whole album and a track of the queue to the end of an existing playlist, and
  to a playlist that did not exist yet, through the same commands the sidebar player uses, on the amplifier. The two
  dialogs (choosing a playlist, naming a new one) were tried by hand. The test playlist was deleted afterwards.
- **Languages of the actions**: play now, shuffle, add next and add last in French and German, compared with the
  BluOS app.
- **Import**: a real playlist of 134 tracks exported from Apple Music, with accents written the way a Mac does, built
  on the player in its order; the tracks the player's library did not know were reported.
- **Renaming and deleting a playlist**: a playlist of 10 tracks made for the test was renamed through the service on
  the amplifier (the copy checked track by track, the old one gone, a text file of it written), a name that
  exists already was refused, and the playlist was deleted again by its name in another case. The ⋮ menu of the panel
  (edit, rename, delete) was tried by hand. A rename of a playlist of moderate length was tried by hand as well; the rename of a very long playlist (hundreds of tracks) was not.
- **Automation examples**: every example of the page was loaded as an automation or a script in the Home Assistant of
  the development setup (so that its structure is accepted), and the templates were evaluated on the real players.
  Two were run: the announcement (with a notification instead of the speech, on the amplifier) and the mute for the
  doorbell (the Pulse mini 2i stayed muted while a test switch was on and was unmuted when it went off). The ones
  that start music, clear lists, rename or delete were not run as automations: the actions they use were tried one
  by one.
- **What is playing**: the `now_playing` answer asked of both players while one played a song and the other was paused
  on a radio station (read-only): the song with its artist, album, CD quality and position, the station with its
  stream format, and the group left empty.
- **Track on air**: a radio station playing on the Pulse mini 2i, with its on-air track shown in the sidebar player, the
  mini player and the media player entity, next to the native app. The "search the library for the artist" button
  found the albums and tracks of an artist of the library, and gave only the "library only" notice between two songs
  (when the station sends no artist).
- **Group attributes**: the Séjour joined to the Pulse mini 2i while it played a station, then taken out again. Both
  media players showed their role and the name of the group, and `none` and no name once alone again. The station was
  not interrupted. The Séjour went from paused to stopped, which changes nothing it plays.
- **Long track line**: the second line of the mini player card, too long for a narrow column (an iPad with two
  sections), scrolls slowly to its end and back instead of being cut, and stays still when it fits.
- **Genres in the search**: searching the library of the Pulse mini 2i for *dance*, *jazz*, *eurodance* and a typo
  (*dnace*) returns the genre first, and a typed Assist request (*play dance on mini 2i*) starts the genre shuffled,
  so it no longer begins with the same song.
- **Clear history**: the Clear buttons of the recent stations and of the recently played rows of the home page, with
  their confirmation, on the Pulse mini 2i.
- **Discs and classical works in the album page**: albums of several discs (with and without the total of discs in the
  tag) show a "Disc N" heading, and classical albums show each work with its composer and its movements in roman
  numbers, tried by hand in the sidebar player on albums written in several ways (numbered movements with a colon, a
  hyphen or a space, movements without numbers, albums of several composers, a single movement of a work). The whole
  library (about 1,800 albums) was also read from the player to look for albums grouped by mistake. Adding a work
  "next", adding it last and playing it at once were each tried on the amplifier while it played a queue of 20
  tracks: the three movements landed in their order (right after the playing track, at the end of the queue, and
  playing from the first movement), nothing else changed, and the queue and the track playing were put back as they
  were.
- **Track playing in the album page**: the row of the track playing is highlighted and follows the player when the
  track changes, tried by hand in the sidebar player on two albums (one of them in classical works).
- **Presets and inputs by name**: a preset by a word of its name, inputs by common names, and the error for a name
  that fits several inputs.

## Music services

Browsing a music service in the sidebar player and the media browser is generic: the player describes what the
service offers and the integration shows it. Only the services below were tried on a real account.

| Service | What was tried |
|---|---|
| Radio (the player's own radio directory) | browsing it in its many ways, playing stations on a chosen player, by hand in the sidebar player |
| TuneIn | browsing and playing stations, presets that start a station, by hand in the sidebar player |
| Radio Paradise | the available stations (about seven), choosing one to send the broadcast to the chosen player, a preset that starts one, by hand in the sidebar player |
| Amazon Music | browsing My Music (playlists, artists, albums, songs, genres), opening an album, the actions of an album, playing a song and an album, by hand in the sidebar player |
| Apple Music ([added to BluOS on 20 October 2026](https://www.bluesound.com/blogs/news/apple-music-now-available-on-bluesound)) | searching (artists, albums, songs), browsing the genres, the page of an artist and of a genre, listing their albums and songs, on the NODE, in the sidebar player. Playing was not tried |

The other services (Deezer, Tidal, Qobuz...) are expected to work the same way but were not tried: if you use one,
please tell us in an [issue](https://github.com/xperseguers/bluos-companion/issues) what works and what does not.

## What is not tested

- other models and firmware, players with several secondary players in a group
- the amplifier switches on other amplifiers than the NAD C368 (the speaker outputs were checked through the
  amplifier's own answer, the sound itself was not listened to), and amplifiers without speaker outputs (simulated only)
- the favourites of the streaming services and favourite playlists, and the import of playlists exported in another
  format than `.m3u8` or from a library that is not organised as artist / album / file (the paths of Windows are
  covered by automated tests only)
- the accounts of the music services other than Amazon Music and Apple Music (Deezer, Tidal...)
- selecting the HDMI ARC input or using the sleep timer of the NODE
- the grouping of classical works for libraries tagged in other ways than the titles seen here (the player does not
  give the work and movement tags, so the works are rebuilt from the titles and a composer tag is needed), and the discs
  and works in the Home Assistant media browser (flat lists there)
- the sidebar player in browsers and tablets other than the ones used during development, and live use on Home
  Assistant versions other than 2026.10, 2026.11 and 2026.12

If something does not work on your player, an [issue](https://github.com/xperseguers/bluos-companion/issues)
with the model and firmware helps a lot.

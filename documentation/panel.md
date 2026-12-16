# The sidebar player

**BluOS Companion** appears in the sidebar of Home Assistant for **every user** (it is not limited to
administrators). It is designed for touch screens: a tablet fixed to a wall in kiosk mode can browse
the music and control the players without leaving Home Assistant.

It only shows BluOS Companion players, not the other media players of Home Assistant.

![The home page](images/panel-home-scrolled.jpg)

## The bottom bar

Always visible, for the player you chose:

- the cover, the title and the artist. **Tap them** to open the full-screen view
- previous / play-pause / next, the **time played and left** (with a slider to move in the track), a button for the
  **queue**
- the **volume**, as a ring that shows the level: tap it and the bar turns into a slider with mute, **−** and **+**,
  then comes back by itself after a few seconds
- a **⋮ menu** with the **player** (it shows the player, or the group "Kitchen + Living room", and opens the list
  of players, to choose where the music plays and to group them), **move playback** (only while the player is
  playing) and the **input** and **sleep timer** of the player

On a phone the bar is more compact: cover, title, play-pause, volume and the ⋮ menu (which also has the queue), and a
thin line along its top edge shows the progress.

## Home page

From top to bottom: a row of **shortcuts** into the library (Artists, Albums, Songs, Genres, Composers,
Favourites), then rows you scroll sideways, each with **View all** when there is more behind: your **presets**,
**recently played**, your **saved playlists** (with the cover of their first track), **recent stations**,
**recently added** albums (View all opens the albums by most recent) and your **sources** (services such as TuneIn or
Deezer, and inputs such as Bluetooth). The titles come from the player, in your language. Items played recently carry a small badge: a folder for your library, a cloud for a music service
(its name shows when you hover it). Services you do not use can
be hidden, see [Configuration](configuration.md).

The **recently played** and **recent stations** rows have a **Clear** button, as in the BluOS app: after a
confirmation the list is emptied on the player, for everyone who uses it. The same is possible from an automation,
see [Developer tools](developer-tools.md).

Presets belong to a player: a player without presets has no presets row.

## Browsing

- **Library**: artists, albums, songs, composers and genres are flat lists grouped by letter, with an **A–Z index**
  at the right edge (on a phone a narrow strip you can drag your finger along). A letter **jumps** to its section and
  you scroll on to the neighbours; the entries of a letter load when you get near it. Letters far away are given back,
  so a big library stays light.
- **Albums** come as a **list** (cover, title, artist, number of tracks) or a **grid**: the **Display** button
  switches, and the choice is remembered. The list of all the albums can be sorted **A → Z**, by **Recent**, **Year**,
  **Decade**, **Artist, then title** or **Artist, then year**, with the letters, years or artists as headers (cards
  of the grid on a wide screen).
- **An artist, a composer or a genre** opens on a page with a few albums (a row to scroll), a few songs and, for a
  genre, a few artists, each with **View all** for the whole list.
- **The ⋮ menu** is the same for every item (albums, songs, artists, genres): Favourite, what the player offers
  (Play now, Shuffle, Add next, Add last...), go to the album and the artist, and **Info**. The Info of a song of the library also gives its technical details
  (file, format, sample rate, sample size, channels), whether it plays or not. A song found by a search
  that has a different artist on its album offers both artists. Lists the player cuts after a few pages offer
  **Show more**.
- **The way back** (arrow, home button) stays at the top while you scroll up and hides while you scroll down; the
  title of the header goes home.
- **Going back**: the arrow goes up one level. From the second level on, a **home** button next to it takes you
  straight back to the start page.
- **The back button of the browser** does the same as the arrow: each page you open (artist, album, genre, search, queue)
  is an entry of the browser history, so going back (or forward) walks through the pages of the panel before leaving it.
- **An album** opens on a page with its cover, the artist, the number of tracks and **Play all** and **Shuffle**
  (Add next, Add last and Favourite behind a ⋮), then its tracks as numbered rows. The number of tracks comes with the
  length of the album, in whole minutes (*17 tracks, 46 minutes*). Every tile has a **⋮** menu and a play button on
  albums.
  - The **track playing** is highlighted in its album, with a speaker (or pause) sign in place of its number.
  - An album of several discs has a **Disc 1**, **Disc 2**... heading between its tracks.
  - **Classical works** are grouped: the composer and the name of the work, then its movements in roman numbers
    (*I. Allegro*), with the length of the work, a play button and a ⋮ menu to **Play now**, **Add next** or **Add
    last** the whole work, its movements in order. The player does not give the work and the movement as tags, so
    they are recognised in the titles (*Work: 1. Movement*, *Work - 1. Movement*, *Work 1. Movement*, or *Work-
    Movement* for several tracks of the same composer) and the tracks need a composer. Anything else stays a plain list.
- **Favourites**: albums, artists and songs of your library also offer **Add to favourites** (or **Remove from
  favourites** when they are one), on their page and in their **⋮** menu. For the **track that is playing**, use
  the heart in the full-screen view. The favourites are the player's own, you
  find them under **Favourites** in the library, in the BluOS app and on every player (they are shared). Removing
  from the *Favourites* list of the BluOS app works as well.
- **Playlists** open to their tracks. Tap a track to play it and carry on with the rest of the playlist.
  Entries the player cannot find anymore (moved files) are not listed.
- **Search** (the field at the top): searches the source you are in, the library from the home page.
  Results are grouped (artists, albums, songs...).
- Use the ⋮ menu next to the title in the full-screen view, in a queue row's ⋮ menu or in a song result's ⋮ menu
  to jump to its **album page** or **artist page**.

![An album page](images/panel-album.jpg)

![Artists, with the A–Z bar](images/panel-artists-letter.jpg)

![The albums, as a grid](images/panel-albums.jpg)

![The page of an artist](images/panel-artist.jpg)

## The queue

The queue button opens the tracks of the current queue, the playing one highlighted. Tap a track to
play it; use ⋮ to move it up or down; the cross removes it. **Shuffle** and **Repeat** (off, all, one track) are
here, since they belong to a queue, not to a single track. **Clear** empties the queue and **Save** keeps it as a
playlist under a name. **Edit** switches the queue to an edit mode: drag a track by its handle to move it, tap the
cross to remove it, then **Done**.

A saved playlist has a **⋮ menu** (on its page, and on its tile or row in the lists) with **Edit**, **Rename** and
**Delete playlist**, so that the page itself keeps what you do most: play, shuffle, add next, add last.

- **Edit** changes a saved playlist without playing it first: reorder and remove tracks the same way, then
  **Save**. The playlist is replaced by the edited list. To save it, the player rebuilds its queue, so what it plays
  at that moment stops.
- **Rename**: the player cannot rename a playlist, so it is copied under the new name, checked track by track, and
  only then is the old one deleted (a copy that is not complete is thrown away and the old playlist stays). What plays
  is not touched. A short playlist takes a second, a long one (hundreds of tracks) some tens of seconds. Only tracks
  of the music library are kept, and the new name must be free.
- **Delete playlist** asks for a confirmation. A text file of the playlist is written first, in the folder of the
  playlist backup, so that [`restore_playlists`](backup-and-restore.md) can bring it back.

The same is possible from an automation, see [Developer tools](developer-tools.md).

![The queue](images/panel-queue.jpg)

## Players, groups and moving music

- The **player** row of the ⋮ menu lists the players, with what each one plays and its group. Choosing one makes it
  the target of everything you do in the panel.
- **Group players**: switch players on or off in the group of the current one. Each member has its own
  volume (slider, − and +), and the group has a volume (− and +, in steps that keep the balance) and a
  mute. **Ungroup all** dissolves the group.
- **Move playback** (in the ⋮ menu) sends what a player is playing (queue and position) to another player, which
  starts it right away while the first pauses. It is only offered for a player that is playing.

![Choosing the player](images/panel-players.jpg)

![The group screen](images/panel-group.jpg)

## Full-screen view

Tap the cover or the title in the bar. The background is the cover itself, blurred. From top to bottom: a big
cover, the title and the artist with a **heart** (add to or remove from the favourites, for tracks of your library)
and a **⋮** menu (favourite, go to the album, go to the artist), the position and the time left, previous /
play-pause / next, and a bottom row with the **volume ring** and the **queue** button. The queue replaces the cover, with
shuffle, repeat, clear and save, and the title and the controls stay in place. On a phone a ⋮ menu in the top corner,
and on a tablet an icon next to the queue button, give the **player**, **move playback**, the **input** (Bluetooth,
TV...) and the **sleep timer**.

![The full-screen view](images/panel-fullscreen.jpg)

## Kiosk tips

- The official [Home Assistant Companion app](https://companion.home-assistant.io) has a built-in kiosk mode that
  hides the sidebar and the header: no third-party app or extra integration is needed. Set it up, then open
  `/bluos-companion` directly. Any other kiosk mode of your choice works as well.
- **Where to put the kiosk button.** The Companion app's kiosk mode shows a small gear button (it can be made
  transparent and moved to a corner) that sits above the page and takes the taps meant for what is under it. The
  **top left** corner is the one that gets in the way least: nothing but the title of the panel (which leads to the home
  page, so tap it further to the right) is there, and the cross of the full screen player is on the right. The
  bottom corners cover the player bar and the close button of the volume control, and the top right
  covers the header buttons (search, Assist, back).
- An old tablet is enough. The panel has no build step and keeps its cards flat, and it has been used
  on a 12.9-inch iPad Pro (1st generation, from 2015) running iPadOS 16.7, the last version that model supports, and stays
  responsive there. This is one real-world report, not a guarantee: other models and setups may differ.
- Buttons get larger on touch screens.
- To keep a wall tablet from being turned up too loud, set the **maximum volume** of the player in its options
  (it applies to the panel, the cards and voice control, not to the BluOS app or the remote).
- The panel remembers the last player you chose in each browser.
- **Full screen player when idle.** In the settings of the device you can choose a delay (30 seconds to 10 minutes):
  when nothing has been touched for that long **and something is playing**, the panel opens the full screen player,
  which suits a tablet on the wall. It does not open over a dialog, while you type in the search field, or when
  nothing plays. A touch anywhere counts as activity, and the cross of the full screen view brings you back to the page you
  were on. It is off by default and, like the back button, set for this device only.
- **The header** has, on the right, the same actions as a dashboard: **Search** (scrolls to the search field and puts the
  cursor in it, handy after scrolling down a long list), **Assist** (opens the Assist dialog of Home Assistant, if
  Assist is set up) and, once configured, the **back** button. On a phone they sit behind the three dots,
  with their names. Assist uses the keyboard shortcut of Home Assistant in a browser (the shortcuts must be on in the
  user profile) and the app's own Assist in the Companion app.
- **A way back to your dashboard.** With the sidebar hidden, nothing leads out of the panel. Open the **More**
  menu (⋯) and choose *Settings of this device*: pick a dashboard (or type another address, for example a view such
  as `/lovelace/lights`) and, if you like, an icon and a name (the title of the dashboard is used otherwise, and shows
  in the menu of a phone). A button with that icon, or the icon of the dashboard, then
  appears in the header and takes you back; a **long press** on it opens the settings again. The settings stay in
  this browser only, so each tablet has its own; a switch there hides the **Assist** button on this device, and
  *Reset the settings of this device* removes everything.

## Languages

English, French and German, following the language of the Home Assistant user. Menu names (Artists,
Albums...) use the official names the BluOS player gives in your language.

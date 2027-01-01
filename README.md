# BluOS Companion

![BluOS Companion for Home Assistant](documentation/images/banner.jpg)

[![Release](https://img.shields.io/github/v/release/xperseguers/bluos-companion)](https://github.com/xperseguers/bluos-companion/releases)
[![Issues](https://img.shields.io/github/issues/xperseguers/bluos-companion)](https://github.com/xperseguers/bluos-companion/issues)
[![Tests](https://img.shields.io/github/actions/workflow/status/xperseguers/bluos-companion/tests.yml?label=tests)](https://github.com/xperseguers/bluos-companion/actions/workflows/tests.yml)
[![Validate](https://img.shields.io/github/actions/workflow/status/xperseguers/bluos-companion/validate.yml?label=hacs%20%26%20hassfest)](https://github.com/xperseguers/bluos-companion/actions/workflows/validate.yml)

A Home Assistant integration for players running BluOS (NAD, Bluesound, DALI...). It brings much of
the BluOS controller app into Home Assistant: a **sidebar player** made for a wall tablet, **dashboard
cards**, search and **voice** control, playlists with a **text backup** that Home Assistant's own
backup carries along.

> This project is independent. It is not affiliated with, endorsed by or sponsored by Lenbrook
> Industries or the BluOS brand. BluOS, NAD, Bluesound and the other names are trademarks of their
> respective owners and are only used to say which players the integration works with.

## What you get

- **A sidebar player** open to every user, for a kiosk tablet, a desktop or a phone: a home page of rows to scroll,
  a library you browse as in the BluOS app (letters you jump to, albums as a list or a grid, pages for an artist or a
  genre), search, a full-screen view with the blurred cover, the queue, playlists with covers, group and volume of
  each player, move the music to another player. [Read more](documentation/panel.md)
- **Dashboard cards**: the presets, playlists or favourite albums of a player as a grid, a compact player, and play buttons for a genre, a preset or
  a playlist.
  [Read more](documentation/cards.md)
- **Voice and AI**: "play Adele on Kitchen" through Assist or an AI agent, with tolerance for typos.
  [Read more](documentation/voice-and-ai.md)
- **Playlist and favourites backup, restore and import** as text files, included in every Home Assistant backup,
  so that the playlists and favourites survive a reset of the player or a move of your music share, and playlists
  exported from Apple Music can be brought to the player.
  [Read more](documentation/backup-and-restore.md)
- **A normal media player** for every player: play, pause, seek, volume, shuffle, repeat, cover art,
  inputs, grouping, a sleep timer and the media browser. [Read more](documentation/configuration.md)
- English, French and German. Status is pushed by the player, no heavy polling. Cover art goes
  through Home Assistant, so it works over HTTPS.

| | |
|---|---|
| ![Home page of the panel](documentation/images/panel-home-scrolled.jpg) | ![Library with the A–Z bar](documentation/images/panel-artists-letter.jpg) |
| ![Full-screen view for a wall tablet](documentation/images/panel-fullscreen.jpg) | ![Dashboard cards](documentation/images/cards-dashboard.jpg) |

## Is this for me?

Home Assistant already ships a Bluesound integration that covers the basics well. BluOS Companion is for you if:

- you want to **browse your library from Home Assistant** (artists, albums, genres, playlists, favourites) instead of
  reaching for the BluOS app;
- you have a **wall tablet** and would like a real player on it, not a row of buttons (it runs
  smoothly even on an old iPad: see [Kiosk tips](documentation/panel.md#kiosk-tips));
- you would like to say **"play Adele in the kitchen"** to Assist or an AI agent;
- you want **playlists and favourites that survive** a reset of the player or a move of your music share;
- you want to **move the music** from one room to another, or manage groups and the queue, from one screen.

If play, pause, volume and presets are all you need, the built-in integration is enough.

### Compared with the built-in integration

| | Built-in Bluesound | BluOS Companion |
|---|:---:|:---:|
| Media player: play, pause, seek, volume, mute, shuffle, cover art | ✅ | ✅ |
| Presets and inputs as sources | ✅ | ✅ |
| Grouping | ✅ | ✅ |
| Sleep timer | Buttons (disabled by default) | Select entity |
| Browse your BluOS library and services | ❌ | ✅ |
| Search | ❌ | ✅ |
| Sidebar player (home, library, full-screen view, queue) | ❌ | ✅ |
| Dashboard cards (presets, player, play button) | ❌ | ✅ |
| Playlists: edit, rename, delete | ❌ | ✅ |
| Move playback to another player | ❌ | ✅ |
| Voice and AI search | ❌ | ✅ |
| Announcements: play a sound or a spoken text (with a chime), then put the music and the volume back | ❌ | ✅ |
| Playlist and favourites backup and restore | ❌ | ✅ |
| Included with Home Assistant | ✅ | Install with Marketplace (formerly HACS) |

The comparison is based on the built-in integration's documentation and personal experience. Corrections are
welcome in an [issue](https://github.com/xperseguers/bluos-companion/issues).

## Requirements

- Home Assistant 2025.6 or newer (tested with 2025.6, 2026.10, 2026.11 and 2026.12, up to 2026.12.4 on Home
  Assistant OS 19.0)
- A BluOS player reachable from Home Assistant on your network (TCP port 11000), ideally with a fixed
  IP address or a DHCP reservation

## Installation

### With HACS / Marketplace (recommended)

BluOS Companion is in the default [HACS](https://hacs.xyz) store, so updates show up in Home Assistant like for any
other integration. Since Home Assistant 2026.11, HACS appears as **Marketplace** in the interface; it is the same
thing. If you do not have it yet, follow the [HACS installation guide](https://hacs.xyz/docs/use/download/download/).

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=xperseguers&repository=bluos-companion&category=integration)

Or by hand: in HACS (*Marketplace* on Home Assistant 2026.11 and later) search for *BluOS Companion*, download it
and restart Home Assistant.

### Manually

Download the latest [release](https://github.com/xperseguers/bluos-companion/releases/latest) and copy the folder
`custom_components/bluos_companion` into the `custom_components` folder of your Home Assistant configuration (next to
`configuration.yaml`), then restart. You will have to update it yourself.

### After an update

Restart Home Assistant, then reload the page **without cache** (Cmd/Ctrl + Shift + R). A tablet or phone app keeps
the old script of the panel and the cards until its cache is cleared: reload it, or clear its cache once. See
[Troubleshooting](documentation/troubleshooting.md#the-sidebar-player-or-a-card-looks-old-after-an-update).

## Quick start

1. **Settings → Devices & services → Add integration → BluOS Companion**, and pick a discovered player or
   enter its IP address ([add it directly](https://my.home-assistant.io/redirect/config_flow_start/?domain=bluos_companion)). Repeat for each player (a player is identified by its MAC address, so a new IP address just
   updates the existing entry).
2. Open **BluOS Companion** in the sidebar. Pick the player with the button in the bottom bar.
3. On a dashboard, **Add card** and pick *BluOS Companion grid*, *BluOS Companion player* or *BluOS Companion play button*.
4. Optional: expose the players to Assist, then type or say "play Adele on Kitchen".

## Documentation

| | |
|---|---|
| [The sidebar player](documentation/panel.md) | home, library, search, queue, groups, kiosk use |
| [Dashboard cards](documentation/cards.md) | the presets (grid) card, the player card and the play button card, with their options |
| [Configuration](documentation/configuration.md) | options of a player, entities, services |
| [Playlist and favourites backup, restore and import](documentation/backup-and-restore.md) | text files, restoring, importing from Apple Music, moving your music share |
| [Voice and AI](documentation/voice-and-ai.md) | sentences, typos, volume, AI agents |
| [Developer tools](documentation/developer-tools.md) | actions, attributes, announcements, the answer to what is playing |
| [Automation examples](documentation/automation-examples.md) | music when you arrive, mute for the doorbell, announce what plays... |
| [Troubleshooting](documentation/troubleshooting.md) | if something does not work |
| [How it was tested](documentation/how-it-was-tested.md) | tested devices, automated tests, what is not tested |
| [Development](documentation/development.md) | run it, test it, contribute |

## Support the project

BluOS Companion is free and developed in spare time. If it is useful to you, you can support its development with
[GitHub Sponsors](https://github.com/sponsors/xperseguers) or a [PayPal donation](https://www.paypal.me/xperseguers/10).
Reporting what works (and what does not) on your player, with its model and firmware, in an
[issue](https://github.com/xperseguers/bluos-companion/issues) helps just as much: only a few devices could be
tested, see [How it was tested](documentation/how-it-was-tested.md).

## Security

Please report vulnerabilities privately, not in a public issue: see the [security policy](SECURITY.md).

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026-2027 Xavier Perseguers.

Menu icons are based on [Material Design Icons](https://pictogrammers.com/library/mdi/)
(Apache License 2.0), see `custom_components/bluos_companion/icons/README.md`.

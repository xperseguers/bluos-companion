# BluOS Companion 4.1.1

A fix release for two small problems: an empty album page, and a button pressed twice before the amplifier was ready.

## Fixed

- **A recently added album that opened an empty page.** The album showed up under the latest albums, but a player could list no track under it yet, so the page said there was nothing to show. The tracks of the album are now read through the songs of the player when its album page is empty, in the sidebar player and in the Media panel.
- **A button pressed twice started the player before the amplifier was ready.** A second request found the script that prepares the amplifier already running, which returns at once, and started the playback too early. Requests now wait for each other.

## Also

- **Documentation.** The page on how it was tested has the new number of automated tests.

## Upgrading

Restart Home Assistant once, then reload the browser page without cache. A tablet in kiosk mode: reload it, or clear the cache of its browser or app once.

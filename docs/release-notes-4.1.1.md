# BluOS Companion 4.1.1

A fix release for an empty album page and a button pressed twice before the amplifier was ready, with the queue now opening where it plays.

## Fixed

- **A recently added album that opened an empty page.** The album showed up under the latest albums, but a player could list no track under it yet, so the page said there was nothing to show. The tracks of the album are now read through the songs of the player when its album page is empty, in the sidebar player and in the Media panel.
- **A button pressed twice started the player before the amplifier was ready.** A second request found the script that prepares the amplifier already running, which returns at once, and started the playback too early. Requests now wait for each other.

## New

- **The queue opens where it is playing.** The queue page of the sidebar player now scrolls to the track that plays, as the full screen view already did, instead of starting at the top of a long queue. A refresh or an edit of the queue does not move the list.

## Also

- **Documentation.** The page on how it was tested has the new number of automated tests.

## Upgrading

Restart Home Assistant once, then reload the browser page without cache. A tablet in kiosk mode: reload it, or clear the cache of its browser or app once.

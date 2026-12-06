# BluOS Companion 4.2.0

A small release that gives the queue the whole screen of a phone or a tablet, and keeps the full screen view in place when the queue opens.

## New

- **More room for the queue in the full screen view.** While the queue is open, the title, the seek bar and the playback controls are hidden, so the list can use the height of the screen instead of three or four items. The volume, the settings and the queue buttons stay at the bottom, and the buttons above the queue are unchanged. Closing the queue brings the player back.

## Fixed

- **The full screen view moved when the queue opened on an iPhone.** Scrolling the queue to the track that plays also moved the view itself, which hid the top bar and left a gap at the bottom. Only the list scrolls now.

## Upgrading

Restart Home Assistant once, then reload the browser page without cache. A tablet in kiosk mode: reload it, or clear the cache of its browser or app once.

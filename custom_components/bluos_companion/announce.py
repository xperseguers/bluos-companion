"""Play a short sound or a stream on a player, then put back what it played."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from homeassistant.exceptions import HomeAssistantError

from .api import BluOSError, Status
from .const import (
    ANNOUNCE_LONG_POLL,
    ANNOUNCE_MAX_DURATION,
    ANNOUNCE_INPUT_SETTLE,
    ANNOUNCE_POLL_INTERVAL,
    ANNOUNCE_SILENCE_POLL,
    ANNOUNCE_START_TIMEOUT,
)
from .coordinator import BluOSCoordinator

_LOGGER = logging.getLogger(__name__)

PLAYING = ("play", "stream", "connecting")


@dataclass(frozen=True, slots=True)
class Sound:
    """A sound to play: its address, and the second after which only silence is left.

    The player goes on with its queue the moment a sound ends, so the next sound is started
    during the silence at the end of this one, when there is a next one.
    """

    url: str
    silent_from: int | None = None


@dataclass(frozen=True, slots=True)
class Before:
    """What a player did before an announcement, as far as it can be put back."""

    status: Status
    volume: int
    # The input that played (of the player or of its amplifier), when it was one
    source: str | None = None

    @property
    def was_playing(self) -> bool:
        """Return whether music was playing."""
        return self.status.state in ("play", "stream")

    @property
    def queue_position(self) -> int | None:
        """Return the position of the track playing in the queue, for a track of the queue."""
        status = self.status
        if status.is_radio or status.stream_url or status.queue_position is None:
            return None
        return status.queue_position


async def _async_wait_for(
    coordinator: BluOSCoordinator,
    url: str,
    started: bool,
    timeout: float,
    silent_from: int | None = None,
) -> bool:
    """Wait until the sound plays (or does not any more), and return whether it did in time.

    The sound is told from the music by its address: when it ends, the player goes on with its
    queue by itself, so "playing" says nothing. The player answers as soon as its status changes,
    so that what comes next is sent while the music that follows the sound has hardly begun.
    With ``silent_from`` the wait ends as soon as the sound is that many seconds in: the player
    gives that position in whole seconds, without telling the status changed, so it is asked often.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    status = await coordinator.client.async_get_status()
    while True:
        playing = status.stream_url == url and status.state in PLAYING
        if playing == started:
            return True
        if playing and silent_from is not None and (status.position or 0) >= silent_from:
            return True
        remaining = deadline - loop.time()
        if remaining <= 0:
            return False
        if status.etag is None or silent_from is not None:
            await asyncio.sleep(ANNOUNCE_SILENCE_POLL if silent_from else ANNOUNCE_POLL_INTERVAL)
            status = await coordinator.client.async_get_status()
        else:
            status = await coordinator.client.async_get_status(
                status.etag, max(1, min(int(remaining), ANNOUNCE_LONG_POLL))
            )


async def _async_put_back(coordinator: BluOSCoordinator, before: Before) -> None:
    """Resume what played before, as the player allows."""
    client = coordinator.client
    status = before.status
    if before.source:
        # An input: the player (and the amplifier it feeds) goes back to it
        await coordinator.async_select_source(before.source)
        return
    if not before.was_playing and status.state != "pause":
        await client.async_stop()
        return
    position = before.queue_position
    if position is not None:
        params = {"id": str(position)}
        if status.can_seek and status.position:
            params["seek"] = str(status.position)
        await client.async_command("/Play", params)
    elif status.stream_url:
        # A station, a preset or an input: it plays again from where it is live
        await client.async_command("/Play", {"url": status.stream_url})
    else:
        await client.async_stop()
        return
    if not before.was_playing:
        await client.async_pause()


async def _async_leave_amplifier_input(coordinator: BluOSCoordinator, before: Before) -> None:
    """Switch the amplifier to the input of the player, and give it time to, before a sound.

    Left to itself the amplifier follows the sound, and misses its first words.
    """
    sync = coordinator.sync
    if sync is None or before.source not in {item.name for item in sync.external_sources}:
        return
    own = next((item for item in sync.external_sources if item.is_bluos), None)
    if own is None or own.name == before.source:
        return
    await coordinator.client.async_select_external_source(own.id)
    await asyncio.sleep(ANNOUNCE_INPUT_SETTLE)


async def async_announce(
    coordinator: BluOSCoordinator, sounds: list[Sound], volume: float | None = None
) -> None:
    """Play sounds one after the other (a chime, then a text), then put back what played.

    The volume is set for all of them, if asked, and put back afterwards. A player grouped under
    another one announces through the primary player, for the whole group, as a command sent to
    it alone would take it out of the group.

    ``volume`` is 0..1 as in Home Assistant. The wait ends with the sound, or after two minutes.
    """
    coordinator = coordinator.group_primary()
    client = coordinator.client
    failed: str | None = None
    try:
        status = await client.async_get_status()
        level = coordinator.volume_level
        before = Before(status, level, coordinator.source_of(status))
        await coordinator.async_prepare_playback()
        if volume is not None and level >= 0:
            await client.async_set_volume(min(round(volume * 100), coordinator.max_volume))
        await _async_leave_amplifier_input(coordinator, before)
        try:
            for index, sound in enumerate(sounds):
                url = sound.url
                await client.async_command("/Play", {"url": url})
                if await _async_wait_for(coordinator, url, True, ANNOUNCE_START_TIMEOUT):
                    # Not the last one: the next starts in the silence at its end
                    silent_from = sound.silent_from if index < len(sounds) - 1 else None
                    await _async_wait_for(
                        coordinator, url, False, ANNOUNCE_MAX_DURATION, silent_from
                    )
                else:
                    failed = url
        finally:
            # Whatever happened, the volume and the music come back
            if volume is not None and level >= 0:
                await client.async_set_volume(level)
            await _async_put_back(coordinator, before)
    except (BluOSError, TimeoutError) as err:
        raise HomeAssistantError(f"BluOS player error: {err}") from err
    if failed:
        # What played is back by now: say why there was nothing to hear
        raise HomeAssistantError(
            f"{coordinator.config_entry.title} did not play {failed.split('?')[0]}. The text to "
            "speech engine may have produced no audio (open the address in a browser: an error "
            "page means the engine failed, try another engine), or the player cannot fetch it "
            "from Home Assistant (check the internal and external URL: the player must resolve "
            "that name and, over https, trust its certificate)"
        )

"""Keep the playback status of a player up to date."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from functools import partial

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    BluOSClient,
    BluOSError,
    Source,
    Status,
    SyncStatus,
    VolumeState,
    genre_play_path,
    playlist_play_path,
)
from .amplifier import BluOSAmplifier
from .cover_check import CoverCheck, async_check_covers
from .names import match_inputs, match_presets, normalize
from .settings import BluOSSettingsCoordinator
from .const import (
    BEFORE_PLAYBACK_TIMEOUT,
    CONF_BEFORE_PLAYBACK,
    CONF_MAX_VOLUME,
    DOMAIN,
    EXTERNAL_SOURCE_URL,
    INDEXING_POLL_INTERVAL,
    INDEXING_START_TIMEOUT,
    LONG_POLL_TIMEOUT,
    MIN_POLL_INTERVAL,
    REFRESH_AFTER_COMMAND,
    RETRY_INTERVAL,
    UNREACHABLE_INTERVAL,
    VOLUME_IDLE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type BluOSConfigEntry = ConfigEntry[BluOSCoordinator]


class BluOSCoordinator(DataUpdateCoordinator[Status]):
    """Track the status of a player through long polling."""

    config_entry: BluOSConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BluOSConfigEntry, client: BluOSClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN)
        self.client = client
        client.on_command = self._schedule_refresh
        self._refreshing = False
        # One script run at a time: a second request waits for it instead of playing before it ended
        self._prepare_lock = asyncio.Lock()
        self.sync: SyncStatus | None = None
        self.settings = BluOSSettingsCoordinator(hass, entry, client)
        self.sources: list[Source] = []
        self._sync_stat: str | None = None
        # Cover (player path) of the first track of a playlist, with the time it was read.
        self.playlist_covers: dict[str, tuple[float, str | None]] = {}
        self.cover_check: CoverCheck | None = None
        self.checking_covers = False
        # Own volume and mute of a secondary player, whose /Status carries the group's
        self.own_volume: VolumeState | None = None
        # The amplifier the player is built into, if it answers on its control port
        self.amplifier: BluOSAmplifier | None = None

    @property
    def is_secondary(self) -> bool:
        """Return whether the player follows another one."""
        return self.sync is not None and self.sync.master is not None

    @property
    def volume_level(self) -> int:
        """Return the own volume of the player (0..100, -1 if fixed), not the group's."""
        if self.is_secondary and self.own_volume is not None:
            return self.own_volume.level
        return self.data.volume

    @property
    def is_muted(self) -> bool:
        """Return whether the player itself is muted, not the group."""
        if self.is_secondary and self.own_volume is not None:
            return self.own_volume.muted
        return self.data.muted

    @property
    def max_volume(self) -> int:
        """Return the volume (0..100) the player may be set to from Home Assistant."""
        return int(self.config_entry.options.get(CONF_MAX_VOLUME, 100))

    def ensure_can_group(self) -> None:
        """Refuse to group the second speaker of a stereo pair: the pair would be split."""
        if self.sync is not None and self.sync.pair_secondary:
            raise HomeAssistantError(
                f"{self.config_entry.title} is the second speaker of a stereo pair, "
                "group the first speaker of the pair instead"
            )

    def _input_name(self, source: Source) -> str:
        """Return the name of a player input, told apart from an amplifier input."""
        if self.sync and any(
            external.name == source.name for external in self.sync.external_sources
        ):
            return f"{source.name} (BluOS)"
        return source.name

    @property
    def source_names(self) -> list[str]:
        """Return the inputs that can be selected."""
        names = [self._input_name(source) for source in self.sources]
        if self.sync:
            names += [source.name for source in self.sync.external_sources]
        return names

    @property
    def active_source(self) -> str | None:
        """Return the active input, if the player is playing one."""
        return self.source_of(self.data)

    def source_of(self, status: Status) -> str | None:
        """Return the input a status says the player plays, if it plays one."""
        if status.stream_url == EXTERNAL_SOURCE_URL and self.sync:
            return self.sync.external_source
        return next(
            (
                self._input_name(source)
                for source in self.sources
                if source.url == status.stream_url
                or (status.input_type_index and source.type_index == status.input_type_index)
            ),
            None,
        )

    async def async_select_source(self, name: str) -> None:
        """Switch to an input of the player or of the amplifier it is built in.

        The exact name is best, but a name without its case or accents, a word of it
        ("wingo") or a common way to say it ("vinyl" for Phono) is understood too.
        """
        inputs: dict[str, tuple[set[str], Callable[[], Awaitable[None]]]] = {}
        for source in self.sources:
            words = set(normalize(f"{source.name} {source.type_index.rsplit('-', 1)[0]}").split())
            inputs[self._input_name(source)] = (
                words,
                partial(self.client.async_select_source, source.type_index),
            )
        for external in self.sync.external_sources if self.sync else ():
            inputs[external.name] = (
                set(normalize(external.name).split()),
                partial(self.client.async_select_external_source, external.id),
            )
        found = match_inputs(name, {key: words for key, (words, _) in inputs.items()})
        if not found:
            raise HomeAssistantError(f"Unknown source: {name}")
        if len(found) > 1:
            raise HomeAssistantError(f"Source {name} is ambiguous: {', '.join(found)}")
        await inputs[found[0]][1]()

    async def async_prepare_playback(self) -> None:
        """Run the script chosen in the options, and wait for it, before something new plays.

        It is for what the player cannot do by itself, such as switching on the amplifier it feeds. It is
        skipped when the player plays already (the amplifier is on), so that changing track costs nothing.
        """
        script = self.config_entry.options.get(CONF_BEFORE_PLAYBACK)
        if not script or self.data.state in ("play", "stream"):
            return
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "media_player", DOMAIN, self.config_entry.unique_id
        )
        # A second request (a button pressed twice) waits for the script that runs, then goes on
        async with self._prepare_lock:
            if self.data.state in ("play", "stream"):
                return
            try:
                async with asyncio.timeout(BEFORE_PLAYBACK_TIMEOUT):
                    # Calling the script as a service waits until it has finished
                    await self.hass.services.async_call(
                        "script",
                        script.split(".", 1)[-1],
                        {"player": entity_id or self.config_entry.title},
                        blocking=True,
                    )
            except TimeoutError as err:
                raise HomeAssistantError(f"The script {script} took too long") from err
            except HomeAssistantError as err:
                raise HomeAssistantError(f"The script {script} failed: {err}") from err

    async def async_play_preset(self, preset: str) -> None:
        """Start a preset of the player, given by its number or by its name."""
        try:
            presets = await self.client.async_get_presets()
        except BluOSError as err:
            raise HomeAssistantError(f"BluOS player error: {err}") from err
        chosen = [item for item in presets if str(item.id) == preset.strip()]
        if not chosen:
            names = {item.name: item for item in presets}
            found = match_presets(preset, list(names))
            if len(found) > 1:
                raise HomeAssistantError(f"Preset {preset} is ambiguous: {', '.join(found)}")
            chosen = [names[found[0]]] if found else []
        if not chosen:
            available = ", ".join(f"{item.id} {item.name}" for item in presets) or "none"
            raise HomeAssistantError(f"Unknown preset: {preset} (presets: {available})")
        await self.async_prepare_playback()
        try:
            await self.client.async_load_preset(chosen[0].id)
        except BluOSError as err:
            raise HomeAssistantError(f"BluOS player error: {err}") from err

    async def _async_find_name(self, kind: str, wanted: str, names: Awaitable[list[str]]) -> str:
        """Return the name a user means, understood without its case or accents, or from a word."""
        try:
            available = await names
        except BluOSError as err:
            raise HomeAssistantError(f"BluOS player error: {err}") from err
        found = match_presets(wanted, available)
        if not found:
            raise HomeAssistantError(f"Unknown {kind}: {wanted}")
        if len(found) > 1:
            raise HomeAssistantError(f"The {kind} {wanted} is ambiguous: {', '.join(found)}")
        return found[0]

    async def async_genre_path(self, genre: str, shuffle: bool = False) -> str:
        """Return the play path of a genre of the library, given by its name."""
        name = await self._async_find_name("genre", genre, self.client.async_get_genres())
        return genre_play_path(name, shuffle)

    async def async_clear_history(self, what: str = "both") -> None:
        """Clear the recent stations, the recently played, or both (what: stations, played, both)."""
        try:
            await self.client.async_clear_history(
                stations=what in ("stations", "both"), played=what in ("played", "both")
            )
        except BluOSError as err:
            raise HomeAssistantError(f"BluOS player error: {err}") from err

    async def _async_play_path(self, path: str, clear_queue: bool) -> None:
        await self.async_prepare_playback()
        try:
            if clear_queue:
                await self.client.async_clear_queue()
            await self.client.async_command(path)
        except BluOSError as err:
            raise HomeAssistantError(f"BluOS player error: {err}") from err

    async def async_play_genre(
        self, genre: str, shuffle: bool = False, clear_queue: bool = False
    ) -> None:
        """Play a genre of the library, in order or shuffled, after the queue is emptied or not."""
        # The genre is looked up first: an unknown one must not empty the queue
        await self._async_play_path(await self.async_genre_path(genre, shuffle), clear_queue)

    async def async_play_playlist(
        self, playlist: str, shuffle: bool = False, clear_queue: bool = False
    ) -> None:
        """Play a saved playlist, in order or shuffled, after the queue is emptied or not."""
        name = await self._async_find_name(
            "playlist", playlist, self.client.async_get_playlist_names()
        )
        await self._async_play_path(playlist_play_path(name, shuffle), clear_queue)

    def group_primary(self) -> BluOSCoordinator:
        """Return the player that leads the group (itself if alone or leading).

        It is the one that holds the library: a player grouped under another one has none.
        """
        if self.sync is not None and self.sync.master is not None:
            primary = self._coordinator_of(self.sync.master.host)
            if primary is None:
                raise HomeAssistantError("The primary player of the group is not configured")
            return primary
        return self

    def _begin_cover_check(self) -> None:
        if self.checking_covers:
            raise HomeAssistantError("The covers are already being checked")
        self.checking_covers = True
        self.async_update_listeners()

    async def _async_run_cover_check(self) -> CoverCheck:
        try:
            try:
                self.cover_check = await async_check_covers(self.group_primary().client)
            except BluOSError as err:
                raise HomeAssistantError(f"BluOS player error: {err}") from err
        finally:
            self.checking_covers = False
            self.async_update_listeners()
        return self.cover_check

    async def async_check_covers(self) -> CoverCheck:
        """Look for the covers the player does not show because they are too large."""
        self._begin_cover_check()
        return await self._async_run_cover_check()

    def async_start_cover_check(self) -> None:
        """Check the covers in the background, the sensor shows the result."""
        self._begin_cover_check()
        self.config_entry.async_create_background_task(
            self.hass, self._async_log_cover_check(), f"{DOMAIN} cover check"
        )

    async def _async_log_cover_check(self) -> None:
        try:
            await self._async_run_cover_check()
        except HomeAssistantError as err:
            _LOGGER.warning("Checking the covers of %s failed: %s", self.config_entry.title, err)

    async def async_reindex(self) -> None:
        """Start reading the library and follow the scan closely until it is over.

        A player grouped under another one does not read the library: the primary does.
        """
        primary = self.group_primary()
        await primary.client.async_reindex()
        for coordinator in {self, primary}:
            coordinator.config_entry.async_create_background_task(
                self.hass, coordinator._async_follow_indexing(), f"{DOMAIN} indexing"
            )

    def _coordinator_of(self, host: str) -> BluOSCoordinator | None:
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            if entry.data[CONF_HOST] == host:
                return entry.runtime_data
        return None

    async def _async_follow_indexing(self) -> None:
        """Poll the status often while the scan runs: its last count is short lived."""
        started = False
        deadline = time.monotonic() + INDEXING_START_TIMEOUT
        while started or time.monotonic() < deadline:
            await asyncio.sleep(INDEXING_POLL_INTERVAL)
            try:
                status = await self.client.async_get_status()
            except BluOSError as err:
                _LOGGER.debug("Status poll failed while indexing: %s", err)
                continue
            self.async_set_updated_data(status)
            if status.indexing:
                started = True
            elif started:
                return

    @callback
    def _schedule_refresh(self) -> None:
        """Read the status again shortly after a command: the long poll alone may be late."""
        if self._refreshing or not self.data:
            return
        self._refreshing = True
        self.config_entry.async_create_background_task(
            self.hass, self._async_refresh_after_command(), f"{DOMAIN} refresh"
        )

    async def _async_refresh_after_command(self) -> None:
        try:
            waited = 0
            for delay in REFRESH_AFTER_COMMAND:
                await asyncio.sleep(delay - waited)
                waited = delay
                try:
                    status = await self.client.async_get_status()
                    await self._async_refresh_sync(status)
                except BluOSError as err:
                    _LOGGER.debug("Refresh after a command failed: %s", err)
                    continue
                self.async_set_updated_data(status)
        finally:
            self._refreshing = False

    async def _async_update_data(self) -> Status:
        try:
            status = await self.client.async_get_status()
            await self._async_refresh_sync(status)
        except BluOSError as err:
            raise UpdateFailed(str(err)) from err
        return status

    async def _async_refresh_sync(self, status: Status) -> None:
        """Reload the group and the inputs when the player says they changed."""
        if self.sync is not None and status.sync_stat == self._sync_stat:
            return
        self.sync = await self.client.async_get_sync_status()
        self._sync_stat = status.sync_stat
        try:
            self.sources = await self.client.async_get_sources()
        except BluOSError as err:
            _LOGGER.debug("Could not list the inputs: %s", err)

    async def async_mute_group(self, mute: bool) -> None:
        """Mute or unmute all the players of the group, which the primary player does."""
        try:
            await self.group_primary().client.async_set_mute(mute, group=True)
        except BluOSError as err:
            raise HomeAssistantError(f"BluOS player error: {err}") from err

    async def async_long_poll(self) -> None:
        """Push status and own volume changes as the player reports them."""
        await asyncio.gather(self._async_poll_status(), self._async_poll_volume())

    async def _async_poll_volume(self) -> None:
        """Follow the own volume and mute of a secondary player, whose /Status shows the group's."""
        while True:
            if not self.is_secondary:
                if self.own_volume is not None:
                    self.own_volume = None
                    self.async_update_listeners()
                await asyncio.sleep(VOLUME_IDLE_INTERVAL)
                continue
            etag = self.own_volume.etag if self.own_volume else None
            try:
                volume = await self.client.async_poll_volume(etag, LONG_POLL_TIMEOUT)
            except BluOSError as err:
                _LOGGER.debug("Volume poll failed: %s", err)
                await asyncio.sleep(RETRY_INTERVAL)
                continue
            if volume != self.own_volume:
                self.own_volume = volume
                self.async_update_listeners()
            await asyncio.sleep(MIN_POLL_INTERVAL)

    async def _async_poll_status(self) -> None:
        """Push status changes as the player reports them."""
        while True:
            etag = self.data.etag if self.data else None
            try:
                status = await self.client.async_get_status(etag, LONG_POLL_TIMEOUT)
                await self._async_refresh_sync(status)
            except BluOSError as err:
                _LOGGER.debug("Status poll failed: %s", err)
                await self._async_mark_unreachable()
                continue
            except Exception:  # noqa: BLE001
                # Whatever happens, keep following the player: a dead loop leaves it stale for good
                _LOGGER.exception("Unexpected error while polling %s", self.config_entry.title)
                await self._async_mark_unreachable()
                continue
            self.async_set_updated_data(status)
            await asyncio.sleep(MIN_POLL_INTERVAL)

    async def _async_mark_unreachable(self) -> None:
        self.last_update_success = False
        self.async_update_listeners()
        await asyncio.sleep(UNREACHABLE_INTERVAL)

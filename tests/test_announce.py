"""Tests for the announcements."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientError
from homeassistant.components.media_player import (
    ATTR_MEDIA_ANNOUNCE,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_CONTENT_TYPE,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    SERVICE_PLAY_MEDIA,
)
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bluos_companion.announce import Sound, _async_wait_for, async_announce
from custom_components.bluos_companion.api import BluOSClient, BluOSError, Status
from custom_components.bluos_companion.const import DOMAIN

from .conftest import BASE, GROUPED_SYNC_STATUS, calls, respond, status_xml

ENTITY_ID = "media_player.sejour"
SOUND = "https://example.com/bell.mp3"


def _status(state: str, **overrides: object) -> Status:
    values: dict[str, object] = {
        "etag": "e",
        "state": state,
        "title": "Song",
        "artist": None,
        "album": None,
        "service": "LocalMusic",
        "image": None,
        "volume": 25,
        "muted": False,
        "shuffle": False,
        "repeat": 2,
        "can_seek": True,
        "position": 42,
        "duration": 200,
        "queue_position": 3,
    }
    return Status(**(values | overrides))


@contextmanager
def _statuses(
    api: AiohttpClientMocker, before: Status, *during: Status, started: bool = True
) -> Iterator[None]:
    """Show what the player did before; the sound starts (or not) and ends at once."""
    with (
        patch.object(BluOSClient, "async_get_status", AsyncMock(return_value=before)),
        patch(
            "custom_components.bluos_companion.announce._async_wait_for",
            AsyncMock(return_value=started),
        ),
    ):
        yield


async def _announce(hass: HomeAssistant, **data: object) -> None:
    await hass.services.async_call(
        DOMAIN, "announce", {"entity_id": ENTITY_ID, "media_id": SOUND} | data, blocking=True
    )


@pytest.mark.parametrize(
    ("before", "expected_back"),
    [
        (
            _status("play"),
            [("/Play", {"id": "3", "seek": "42"})],
        ),
        (
            _status("play", service="TuneIn", stream_url="TuneIn:s6814", queue_position=None),
            [("/Play", {"url": "TuneIn:s6814"})],
        ),
        (
            _status("pause"),
            [("/Play", {"id": "3", "seek": "42"}), ("/Pause", {})],
        ),
        (_status("stop"), [("/Stop", {})]),
        (_status("play", queue_position=None), [("/Stop", {})]),
    ],
)
async def test_what_played_is_put_back(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    before: Status,
    expected_back: list[tuple[str, dict[str, str]]],
) -> None:
    """The announcement plays, and the track, the station or the pause comes back."""
    with _statuses(player_api, before, _status("stream", stream_url=SOUND), _status("stop")):
        await _announce(hass)
    assert calls(player_api) == [("/Play", {"url": SOUND})] + expected_back


async def test_the_volume_is_set_and_put_back(
    hass: HomeAssistant, init_integration: MockConfigEntry, player_api: AiohttpClientMocker
) -> None:
    """The announcement is louder or quieter, and the volume comes back before the music."""
    with _statuses(player_api, _status("play"), _status("stream", stream_url=SOUND), _status("stop")):
        await _announce(hass, volume=0.4)
    assert calls(player_api) == [
        ("/Volume", {"level": "40"}),
        ("/Play", {"url": SOUND}),
        ("/Volume", {"level": "25"}),
        ("/Play", {"id": "3", "seek": "42"}),
    ]


async def test_the_music_comes_back_when_the_sound_never_starts(
    hass: HomeAssistant, init_integration: MockConfigEntry, player_api: AiohttpClientMocker
) -> None:
    """A sound that does not start is waited for a while, then what played comes back."""
    with _statuses(player_api, _status("play"), started=False):
        with pytest.raises(HomeAssistantError, match="did not play"):
            await _announce(hass)
    assert calls(player_api)[-1] == ("/Play", {"id": "3", "seek": "42"})


async def test_a_failure_is_an_error_and_the_music_comes_back(
    hass: HomeAssistant, init_integration: MockConfigEntry, player_api: AiohttpClientMocker
) -> None:
    """The player refuses the sound: the error is raised, the volume is put back."""
    with _statuses(player_api, _status("play")):
        respond(player_api, f"{BASE}/Play", params={"url": SOUND}, exc=ClientError("refused"))
        with pytest.raises(HomeAssistantError):
            await _announce(hass, volume=0.4)
    assert calls(player_api)[0] == ("/Volume", {"level": "40"})
    assert calls(player_api)[-2:] == [("/Volume", {"level": "25"}), ("/Play", {"id": "3", "seek": "42"})]


async def test_the_media_player_announces(
    hass: HomeAssistant, init_integration: MockConfigEntry, player_api: AiohttpClientMocker
) -> None:
    """The standard play_media with announce does the same."""
    with _statuses(player_api, _status("play"), _status("stream", stream_url=SOUND), _status("stop")):
        await hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            SERVICE_PLAY_MEDIA,
            {
                ATTR_ENTITY_ID: ENTITY_ID,
                ATTR_MEDIA_CONTENT_TYPE: "music",
                ATTR_MEDIA_CONTENT_ID: SOUND,
                ATTR_MEDIA_ANNOUNCE: True,
            },
            blocking=True,
        )
    assert calls(player_api) == [
        ("/Play", {"url": SOUND}),
        ("/Play", {"id": "3", "seek": "42"}),
    ]


async def test_a_chime_comes_first(
    hass: HomeAssistant, init_integration: MockConfigEntry, player_api: AiohttpClientMocker
) -> None:
    """The chime plays to its end, then the sound, and what played comes back once."""
    hass.config.internal_url = "http://ha.local:8123"
    chime = "http://ha.local:8123/bluos_companion/sounds/chime.mp3"
    with _statuses(player_api, _status("play")):
        await _announce(hass, chime=True)
    played = [(path, query.get("url", "").split("?")[0]) for path, query in calls(player_api)]
    assert played == [("/Play", chime), ("/Play", SOUND), ("/Play", "")]


async def test_a_secondary_player_announces_through_its_primary(
    hass: HomeAssistant, init_integration: MockConfigEntry, player_api: AiohttpClientMocker
) -> None:
    """A command sent to a player of a group would take it out of the group: the primary plays."""
    primary = init_integration.runtime_data
    secondary = MagicMock()
    secondary.group_primary.return_value = primary
    with _statuses(player_api, _status("play"), _status("stream", stream_url=SOUND), _status("stop")):
        await async_announce(secondary, [Sound(SOUND)])
    assert calls(player_api) == [
        ("/Play", {"url": SOUND}),
        ("/Play", {"id": "3", "seek": "42"}),
    ]


@pytest.mark.parametrize(
    ("state", "started", "expected"),
    [
        ("stream", True, True),
        ("connecting", True, True),
        ("play", True, False),
        ("play", False, True),
        ("stream", False, False),
    ],
)
async def test_the_sound_is_told_from_the_music_by_its_address(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    state: str,
    started: bool,
    expected: bool,
) -> None:
    """The player goes on with its queue when a sound ends: only the address says it is over."""
    status = _status(state, stream_url=SOUND if state in ("stream", "connecting") else None)
    with patch.object(BluOSClient, "async_get_status", AsyncMock(return_value=status)):
        # No time to wait: one look at the player
        found = await _async_wait_for(init_integration.runtime_data, SOUND, started, 0)
    assert found is expected


async def test_the_end_of_the_sound_is_waited_for_with_a_long_poll(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The player answers as soon as its status changes: what comes next is not delayed."""
    playing = _status("stream", stream_url=SOUND, etag="one")
    over = _status("play", etag="two")
    status = AsyncMock(side_effect=[playing, over])
    with patch.object(BluOSClient, "async_get_status", status):
        assert await _async_wait_for(init_integration.runtime_data, SOUND, False, 30)
    assert status.await_args_list[0].args == ()
    assert status.await_args_list[1].args == ("one", 5)


@pytest.mark.parametrize(
    ("position", "expected"),
    [(0, False), (1, False), (2, True), (3, True)],
)
async def test_the_next_sound_starts_in_the_silence_of_the_one_before(
    hass: HomeAssistant, init_integration: MockConfigEntry, position: int, expected: bool
) -> None:
    """A sound that is two seconds in has only silence left: it does not have to end."""
    status = _status("stream", stream_url=SOUND, position=position)
    with (
        patch.object(BluOSClient, "async_get_status", AsyncMock(return_value=status)),
        patch("custom_components.bluos_companion.announce.asyncio.sleep", new=AsyncMock()),
    ):
        found = await _async_wait_for(init_integration.runtime_data, SOUND, False, 0, 2)
    assert found is expected


@pytest.mark.parametrize(
    ("stream_url", "restored"),
    [
        # An input of the amplifier the player is built in: selected again by its id
        ("Capture:External", [("/ExternalSource", {"id": "5"})]),
        # An input of the player: selected again by its type
        ("Capture:bluez:bluetooth", [("/Play", {"inputTypeIndex": "bluetooth-1"})]),
        # The player may name the stream otherwise than its list of inputs does
        ("Capture:hw:other", [("/Play", {"inputTypeIndex": "bluetooth-1"})]),
    ],
)
async def test_an_input_is_selected_again(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    stream_url: str,
    restored: list[tuple[str, dict[str, str]]],
) -> None:
    """After an announcement the player, and its amplifier, go back to the input they were on."""
    coordinator = init_integration.runtime_data
    respond(
        player_api,
        f"{BASE}/SyncStatus",
        text=GROUPED_SYNC_STATUS.replace('name="AppleTV"', 'name="Phono"'),
    )
    respond(player_api, f"{BASE}/ExternalSource", text="<externalSource/>")
    respond(player_api, f"{BASE}/Status", text=status_xml(syncStat="2"))
    await coordinator.async_refresh()
    assert coordinator.sync.external_source == "Phono"
    player_api.mock_calls.clear()
    before = _status(
        "stop",
        stream_url=stream_url,
        queue_position=0,
        input_type_index="bluetooth-1" if "bluez" in stream_url or "other" in stream_url else None,
    )
    with (
        _statuses(player_api, before),
        patch("custom_components.bluos_companion.announce.asyncio.sleep", new=AsyncMock()),
    ):
        await _announce(hass)
    if stream_url == "Capture:External":
        # The amplifier is on the input of the player before the sound, then goes back
        assert calls(player_api)[0] == ("/ExternalSource", {"id": "9"})
        player_api.mock_calls.pop(0)
    assert calls(player_api)[0] == ("/Play", {"url": SOUND})
    assert calls(player_api)[-len(restored) :] == restored

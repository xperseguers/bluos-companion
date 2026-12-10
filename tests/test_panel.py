"""Tests for the sidebar panel and its websocket API."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.components import frontend
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bluos_companion.const import PANEL_PATH

from .conftest import (
    BASE,
    GROUPED_SYNC_STATUS,
    HOST,
    browse_url,
    calls,
    respond,
    status_xml,
)

LIBRARY_MENU = """<browse type="menu">
  <item browseKey="LocalMusic:Artist/x" text="Artists" type="link"></item>
  <item browseKey="LocalMusic:Album/x" text="Albums" type="link"></item>
  <item browseKey="LocalMusic:Playlist/x" text="Playlists" type="link"></item>
  <item browseKey="LocalMusic:MG/LocalMusic-Favourites" text="Favourites" type="link"></item>
  <item playURL="/Add?playnow=1" text="Not a menu" type="track"></item>
</browse>"""
ROOT = """<browse type="menu">
  <item browseKey="BluOS:" text="Playlists" image="/images/ci_myplaylists.png" type="link"></item>
  <item playURL="/Play?url=Capture%3Abluez%3Abluetooth" text="Bluetooth" type="audio"></item>
  <item browseKey="LocalMusic:" text="Library" image="/images/LibraryIcon.png" type="link"></item>
  <item browseKey="LocalMusic:Albums" playURL="/Add?playnow=1&amp;album=x" text="Albums" text2="Artist" type="album"></item>
</browse>"""


async def test_panel_is_registered_for_everyone_and_removed(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The panel is in the sidebar for non-admins and goes away with the last player."""
    panel = hass.data[frontend.DATA_PANELS][PANEL_PATH]
    assert panel.require_admin is False
    assert panel.sidebar_title == "BluOS Companion"

    await hass.config_entries.async_unload(init_integration.entry_id)
    assert PANEL_PATH not in hass.data[frontend.DATA_PANELS]


@pytest.mark.parametrize(
    "module",
    [
        "bluos-companion-presets-card.js",
        "bluos-companion-player-card.js",
        "bluos-companion-play-button-card.js",
    ],
)
async def test_card_modules_are_loaded_by_the_frontend(
    hass: HomeAssistant, init_integration: MockConfigEntry, module: str
) -> None:
    """The cards are available in the card picker without a manual resource."""
    urls = hass.data[frontend.DATA_EXTRA_MODULE_URL].urls
    assert any(url.startswith(f"/bluos_companion/panel/{module}?v=") for url in urls)


async def test_subscribe_pushes_players(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
) -> None:
    """Subscribing sends the state of every player with a signed cover URL."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "bluos_companion/subscribe"})
    assert (await client.receive_json())["success"]
    event = (await client.receive_json())["event"]

    [player] = event["players"]
    assert player["entry_id"] == init_integration.entry_id
    assert player["name"] == "Séjour"
    assert player["configuration_url"] == f"http://{HOST}"
    assert (player["title"], player["artist"], player["state"]) == (
        "Rolling In the Deep",
        "Adele",
        "play",
    )
    assert player["volume"] == 25
    assert player["image"].startswith(
        f"/api/bluos_companion/{init_integration.entry_id}/artwork?path="
    )
    assert player["group"] == {"name": None, "master": None, "slaves": []}
    assert (player["sleep"], player["sleep_options"]) == (0, [15, 30, 45, 60, 90])
    assert player["entity_id"] == "media_player.sejour"
    assert player["sources"] == ["Bluetooth"]
    assert player["source"] is None


@pytest.mark.parametrize(
    ("action", "value", "path", "query"),
    [
        ("play", None, "/Play", {}),
        ("pause", None, "/Pause", {}),
        ("stop", None, "/Stop", {}),
        ("next", None, "/Skip", {}),
        ("previous", None, "/Back", {}),
        ("seek", 42, "/Play", {"seek": "42"}),
        ("volume", 30, "/Volume", {"level": "30"}),
        ("volume", 250, "/Volume", {"level": "100"}),
        ("mute", True, "/Volume", {"mute": "1"}),
        ("shuffle", False, "/Shuffle", {"state": "0"}),
        ("repeat", 1, "/Repeat", {"state": "1"}),
    ],
)
async def test_control(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    action: str,
    value: Any,
    path: str,
    query: dict[str, str],
) -> None:
    """Controls are translated into player commands."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/control",
            "entry_id": init_integration.entry_id,
            "action": action,
            **({} if value is None else {"value": value}),
        }
    )
    assert (await client.receive_json())["success"]
    assert calls(player_api) == [(path, query)]


async def test_control_errors(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Unknown players and player failures are reported."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/control", "entry_id": "nope", "action": "play"}
    )
    assert (await client.receive_json())["error"]["message"] == "Unknown player"

    respond(player_api, f"{BASE}/Play", status=500)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/control",
            "entry_id": init_integration.entry_id,
            "action": "play",
        }
    )
    assert (await client.receive_json())["error"]["message"].startswith(
        "BluOS player error"
    )


async def test_browse_root_and_menu(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The root lists the sources; only items that expand or play are kept."""
    respond(player_api, f"{BASE}/Browse", text=ROOT)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id}
    )
    items = (await client.receive_json())["result"]["items"]

    assert calls(player_api) == [("/Browse", {})]
    assert [item["title"] for item in items] == [
        "Playlists",
        "Bluetooth",
        "Library",
        "Albums",
    ]
    assert items[0]["browse_key"] == "BluOS:"
    assert items[0]["play_path"] is None
    assert items[1]["play_path"].startswith("/Play?url=Capture")
    assert items[2]["image"] == "/bluos_companion/icons/library.svg"
    assert items[3]["play_path"].startswith("/Add?")
    assert items[3]["browse_key"] == "LocalMusic:Albums"


async def test_browse_translates_library_menu(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Library menu links get the French names of the player and our own icons."""
    hass.config.language = "fr"
    respond(
        player_api,
        f"{BASE}/Browse",
        text='<browse type="menu"><item browseKey="x" text="Songs" type="link"></item></browse>',
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/browse",
            "entry_id": init_integration.entry_id,
            "key": "LocalMusic:",
        }
    )
    [item] = (await client.receive_json())["result"]["items"]
    assert calls(player_api) == [("/Browse", {"key": "LocalMusic:"})]
    assert item["title"] == "Chansons"
    assert item["image"] == "/bluos_companion/icons/songs.svg"


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        ("/Add?playnow=1&album=x", True),
        ("/Load?service=BluOS&name=a", True),
        ("/Reboot", False),
        ("/Play?url=http%3A%2F%2Fevil", False),
        ("/Play?url=HTTPS%3A%2F%2Fevil", False),
        ("/Play?url=http://evil", False),
        ("/Play?url=TuneIn%3As6814&title1=x", True),
        ("/Play?url=TuneIn:s6814", True),
        ("/Play?url=Capture%3Abluez%3Abluetooth", True),
        ("/Play?url=%2FAdd%3Fplaynow%3D1%26service%3DAmazon%26url%3Dhttps%253A%252F%252Fx%252F&title=T", True),
        ("/Play?url=%2FReboot", False),
        ("/Play?url=%2F%2Fevil.example", False),
        ("/Play?url=/Add?playnow=1&service=Amazon", True),
    ],
)
async def test_play_only_allowed_paths(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    path: str,
    allowed: bool,
) -> None:
    """Only play URLs are forwarded to the player."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/play",
            "entry_id": init_integration.entry_id,
            "path": path,
        }
    )
    response = await client.receive_json()
    assert response["success"] is allowed
    assert len(calls(player_api)) == allowed


async def test_browse_reports_the_search_key(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The panel learns which key searches the source it is browsing."""
    respond(
        player_api,
        f"{BASE}/Browse",
        text='<browse searchKey="LocalMusic:Search" type="menu"><item browseKey="x" text="Albums" type="link"/></browse>',
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id}
    )
    assert (await client.receive_json())["result"]["search_key"] == "LocalMusic:Search"


async def test_search_groups_results_by_category(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A search returns the first results of each category, without empty ones."""
    respond(
        player_api,
        browse_url("LocalMusic:Search"),
        text="""<browse type="menu">
  <item browseKey="artists-key" text="Artists" type="link"/>
  <item browseKey="songs-key" text="Songs" type="link"/>
  <item browseKey="composers-key" text="Composers" type="link"/>
</browse>""",
    )
    respond(
        player_api,
        browse_url("artists-key"),
        text='<browse><item browseKey="a" text="Adele" type="artist"/></browse>',
    )
    respond(
        player_api,
        browse_url("songs-key"),
        text='<browse><item playURL="/Add?playnow=1&amp;file=x" text="Hello" text2="Adele" type="track"/></browse>',
    )
    respond(player_api, browse_url("composers-key"), text="<browse/>")
    hass.config.language = "fr"
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {
            "type": "bluos_companion/search",
            "entry_id": init_integration.entry_id,
            "key": "LocalMusic:Search",
            "query": "adele",
        }
    )
    groups = (await client.receive_json())["result"]["groups"]

    assert [group["title"] for group in groups] == ["Artistes", "Chansons"]
    assert groups[0]["items"][0]["title"] == "Adele"
    assert groups[1]["items"][0]["play_path"].startswith("/Add?")
    assert calls(player_api)[0] == (
        "/Browse",
        {"key": "LocalMusic:Search", "q": "adele"},
    )


async def test_search_rejects_an_empty_query(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
) -> None:
    """An empty search is refused before reaching the player."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/search",
            "entry_id": init_integration.entry_id,
            "key": "LocalMusic:Search",
            "query": "",
        }
    )
    assert (await client.receive_json())["success"] is False


async def test_search_skips_failing_categories(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A category the player cannot list does not hide the others, unless all fail."""
    respond(
        player_api,
        browse_url("Svc:Search"),
        text='<browse><item browseKey="ok" text="Albums" type="link"/><item browseKey="bad" text="Artists" type="link"/></browse>',
    )
    respond(
        player_api,
        browse_url("ok"),
        text='<browse><item browseKey="a" text="21" type="album"/></browse>',
    )
    respond(player_api, browse_url("bad"), status=500)
    client = await hass_ws_client(hass)
    request = {
        "type": "bluos_companion/search",
        "entry_id": init_integration.entry_id,
        "key": "Svc:Search",
        "query": "x",
    }

    await client.send_json_auto_id(request)
    groups = (await client.receive_json())["result"]["groups"]
    assert [group["title"] for group in groups] == ["Albums"]

    respond(player_api, browse_url("ok"), status=500)
    await client.send_json_auto_id(request)
    assert (await client.receive_json())["success"] is False


async def test_browse_root_hides_services(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Hidden services are left out of the root, but not of deeper levels."""
    respond(player_api, f"{BASE}/Browse", text=ROOT)
    hass.config_entries.async_update_entry(
        init_integration, options={"hidden_services": ["BluOS:"]}
    )
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id}
    )
    root = (await client.receive_json())["result"]["items"]
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/browse",
            "entry_id": init_integration.entry_id,
            "key": "Any:",
        }
    )
    deeper = (await client.receive_json())["result"]["items"]

    assert [item["title"] for item in root] == ["Bluetooth", "Library", "Albums"]
    assert [item["title"] for item in deeper] == [
        "Playlists",
        "Bluetooth",
        "Library",
        "Albums",
    ]


async def test_actions_only_allow_play_urls(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Play and queue actions are returned, favourites and others are not."""
    respond(
        player_api,
        browse_url("ctx"),
        text="""<browse type="contextMenu">
  <item actionURL="/AddFavourite?album=21" text="Favourite" type="favourite-add"></item>
  <item actionURL="/Add?album=21&amp;playnow=1" text="Play now" type="add-now"></item>
  <item actionURL="/Reboot" text="Reboot" type="add-last"></item>
  <item actionURL="/Add?album=21&amp;playnow=-1&amp;where=last" text="Add last" type="addAll-last"></item>
</browse>""",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/actions",
            "entry_id": init_integration.entry_id,
            "key": "ctx",
        }
    )
    actions = (await client.receive_json())["result"]["actions"]
    assert [(action["type"], action["title"]) for action in actions] == [
        ("add-now", "Play now"),
        ("addAll-last", "Add last"),
    ]


async def test_browse_items_carry_the_context_key(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The panel can open the actions of an item."""
    respond(
        player_api,
        f"{BASE}/Browse",
        text='<browse><item browseKey="b" contextMenuKey="ctx" text="21" type="album"/></browse>',
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id, "key": "x"}
    )
    [item] = (await client.receive_json())["result"]["items"]
    assert item["context_key"] == "ctx"


async def test_queue_lists_tracks_with_covers(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
) -> None:
    """The queue gives the position of each track, with a signed cover."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/queue", "entry_id": init_integration.entry_id}
    )
    items = (await client.receive_json())["result"]["items"]
    assert [(item["position"], item["title"]) for item in items] == [
        (0, "U Got the Look"),
        (1, "Kiss"),
    ]
    assert items[0]["image"].startswith("/api/bluos_companion/")
    assert items[1]["image"] is None
    # What the player says of the audio is passed on, for a badge
    assert [item["quality"] for item in items] == ["cd", ""]


@pytest.mark.parametrize(
    ("message", "path", "query"),
    [
        ({"action": "play", "position": 3}, "/Play", {"id": "3"}),
        ({"action": "remove", "position": 2}, "/Delete", {"id": "2"}),
        ({"action": "move", "position": 2, "to": 8}, "/Move", {"old": "2", "new": "8"}),
        ({"action": "clear"}, "/Clear", {}),
        ({"action": "save", "name": "  Dinner Music "}, "/Save", {"name": "Dinner Music"}),
    ],
)
async def test_queue_actions(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    message: dict[str, Any],
    path: str,
    query: dict[str, str],
) -> None:
    """Queue actions are translated into player commands."""
    player_api.get(f"{BASE}/Delete", text="<deleted>1</deleted>")
    player_api.get(f"{BASE}/Move", text="<moved/>")
    player_api.get(f"{BASE}/Save", text="<saved><entries>2</entries></saved>")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/queue_action",
            "entry_id": init_integration.entry_id,
            **message,
        }
    )
    assert (await client.receive_json())["success"]
    assert calls(player_api) == [(path, query)]


@pytest.mark.parametrize(
    "message",
    [{"action": "remove"}, {"action": "move", "position": 1}, {"action": "save"}, {"action": "save", "name": " "}],
)
async def test_queue_action_needs_its_parameters(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    message: dict[str, Any],
) -> None:
    """Incomplete queue actions never reach the player."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/queue_action",
            "entry_id": init_integration.entry_id,
            **message,
        }
    )
    assert (await client.receive_json())["success"] is False
    assert calls(player_api) == []


async def test_snapshot_has_the_queue_position(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The panel knows which track of which queue is playing."""
    respond(
        player_api,
        f"{BASE}/Status",
        text=status_xml(
            song="4",
            pid="1491",
            prid="7",
            preset_name="NRJ",
            streamUrl="TuneIn:s170914",
        ),
    )
    await init_integration.runtime_data.async_refresh()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "bluos_companion/subscribe"})
    await client.receive_json()
    [player] = (await client.receive_json())["event"]["players"]
    assert (player["queue_id"], player["queue_position"]) == ("1491", 4)
    assert player["presets_id"] == "7"
    assert (player["stream_url"], player["preset_name"]) == ("TuneIn:s170914", "NRJ")


@pytest.mark.parametrize(
    ("service", "expected"), [("LocalMusic", "/music/a.m4a"), ("TuneIn", None)]
)
async def test_subscribe_tells_the_file_of_a_track_of_the_library(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    service: str,
    expected: str | None,
) -> None:
    """The panel marks the track playing in an album by its file (only for the library)."""
    respond(
        player_api,
        f"{BASE}/Status",
        text=status_xml(service=service, fn="/music/a.m4a"),
    )
    await init_integration.runtime_data.async_refresh()
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "bluos_companion/subscribe"})
    await client.receive_json()
    [player] = (await client.receive_json())["event"]["players"]

    assert player["file"] == expected


async def test_locate_finds_the_album_and_the_artist(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The album is searched by title and matched on its (album) artist."""
    respond(
        player_api,
        browse_url("LocalMusic:Search"),
        text='<browse><item browseKey="albums-key" text="Albums" type="link"/></browse>',
    )
    respond(
        player_api,
        browse_url("albums-key"),
        text="""<browse>
  <item browseKey="other" contextMenuKey="cm-other" text="Hits" text2="Someone" type="album"/>
  <item browseKey="various" contextMenuKey="cm-various" text="Hits" text2="Various Artists" type="album"/>
  <item browseKey="longer" text="Hits 2" text2="Prince" type="album"/>
</browse>""",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/locate",
            "entry_id": init_integration.entry_id,
            "album": "Hits",
            "artist": "Meat Loaf & Co",
        }
    )
    result = (await client.receive_json())["result"]

    assert result["album"] == {
        "title": "Hits",
        "subtitle": "Various Artists",
        "browse_key": "various",
        "context_key": "cm-various",
        "image": None,
        "tracks": None,
    }
    assert result["artist"]["browse_key"] == (
        "LocalMusic:MG/LocalMusic-Artist?artist=Meat+Loaf+%26+Co"
    )


async def test_locate_searches_a_word_of_the_title(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Punctuation in a title does not reach the player's search."""
    respond(player_api, browse_url("LocalMusic:Search"), text="<browse/>")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/locate",
            "entry_id": init_integration.entry_id,
            "album": "Recommence-moi",
        }
    )
    await client.receive_json()
    assert calls(player_api) == [
        ("/Browse", {"key": "LocalMusic:Search", "q": "Recommence"})
    ]


async def test_locate_without_a_match(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """An album missing from the library is reported as null."""
    respond(player_api, browse_url("LocalMusic:Search"), text="<browse/>")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/locate",
            "entry_id": init_integration.entry_id,
            "album": "Nope",
        }
    )
    assert (await client.receive_json())["result"] == {"artist": None, "album": None}


async def test_presets_with_signed_images(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
) -> None:
    """The presets keep their order, with a usable image URL or none."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/presets", "entry_id": init_integration.entry_id}
    )
    presets = (await client.receive_json())["result"]["presets"]
    assert [(preset["id"], preset["name"]) for preset in presets] == [
        (1, "RTS La Première"),
        (2, "Rouge FM"),
        (3, "No image"),
    ]
    assert [preset["url"] for preset in presets] == ["TuneIn:s6809", "TuneIn:s58290", "TuneIn:s1"]
    assert presets[0]["image"].startswith("/api/bluos_companion/")
    assert presets[1]["image"] == "https://cdn.example/s58290.png"
    assert presets[2]["image"] is None


async def test_control_selects_a_source(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Inputs are selected by name, an unknown one is refused."""
    player_api.get(f"{BASE}/Play", text="<ok/>")
    client = await hass_ws_client(hass)
    request = {
        "type": "bluos_companion/control",
        "entry_id": init_integration.entry_id,
        "action": "source",
    }

    await client.send_json_auto_id({**request, "value": "Bluetooth"})
    assert (await client.receive_json())["success"]
    assert calls(player_api) == [("/Play", {"inputTypeIndex": "bluetooth-1"})]

    await client.send_json_auto_id({**request, "value": "Nope"})
    assert (await client.receive_json())["error"]["message"] == "Unknown source: Nope"


@pytest.fixture
def capped(hass: HomeAssistant, init_integration: MockConfigEntry) -> MockConfigEntry:
    """Limit the volume of the player to 40."""
    hass.config_entries.async_update_entry(init_integration, options={"max_volume": 40})
    return init_integration


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"action": "volume", "value": 90}, [("/Volume", {"level": "40"})]),
        ({"action": "volume", "value": 30}, [("/Volume", {"level": "30"})]),
        ({"action": "volume_step", "value": -2}, [("/Volume", {"db": "-2", "tell_slaves": "0"})]),
    ],
)
async def test_maximum_volume_is_enforced_by_the_panel(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    capped: MockConfigEntry,
    player_api: AiohttpClientMocker,
    message: dict[str, Any],
    expected: list[tuple[str, dict[str, str]]],
) -> None:
    """The panel cannot set the volume above the maximum, lowering it is allowed."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/control", "entry_id": capped.entry_id, **message}
    )
    assert (await client.receive_json())["success"]
    assert calls(player_api) == expected


async def test_volume_steps_up_stop_at_the_maximum(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    capped: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A player already at its maximum is not turned up (the volume is 25, maximum 20)."""
    hass.config_entries.async_update_entry(capped, options={"max_volume": 20})
    respond(player_api, f"{BASE}/Volume", text='<volume mute="0">25</volume>')
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/control",
            "entry_id": capped.entry_id,
            "action": "volume_step",
            "value": 2,
        }
    )
    assert (await client.receive_json())["success"]
    assert calls(player_api) == [("/Volume", {})]
    await client.send_json_auto_id({"type": "bluos_companion/subscribe"})
    await client.receive_json()
    assert (await client.receive_json())["event"]["players"][0]["max_volume"] == 20


async def test_home_page_groups(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The start page has the presets, the recent albums and the (visible) sources."""
    respond(player_api, f"{BASE}/Browse", text=ROOT)
    respond(player_api, browse_url("LocalMusic:"), text=LIBRARY_MENU)
    hass.config_entries.async_update_entry(
        init_integration, options={"hidden_services": ["BluOS:"]}
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/home", "entry_id": init_integration.entry_id}
    )
    groups = (await client.receive_json())["result"]["groups"]

    # The shortcuts into the library first, then the presets and what was played
    assert [group["title"] for group in groups] == [
        "Library",
        "Presets",
        "Recently Played",
        "Recent Stations",
        "Recently added",
        "Sources",
    ]
    assert [group["kind"] for group in groups][:3] == ["library", "presets", "recent"]
    assert groups[4]["view_all"]["sort"] == "recent"
    library, presets, recent, stations, albums, sources = (group["items"] for group in groups)
    assert [(item["title"], item["image"]) for item in library] == [
        ("Artists", "/bluos_companion/icons/artists.svg"),
        ("Albums", "/bluos_companion/icons/albums.svg"),
        ("Favourites", "/bluos_companion/icons/favourites.svg"),
    ]
    assert library[0]["browse_key"] == "LocalMusic:Artist/x"
    assert [(item["type"], item["title"]) for item in recent] == [
        ("album", "Io Canto 2"),
        ("song", "Je te donne"),
    ]
    assert recent[1]["context_key"].startswith("LocalMusic:CM/LocalMusic-Song?")
    assert [item["title"] for item in stations] == ["Radio Swiss Jazz"]
    assert stations[0]["play_path"] == "/Play?url=TuneIn%3As6814&title1=Radio+Swiss+Jazz"
    assert [item["play_path"] for item in presets] == [
        "/Preset?id=1",
        "/Preset?id=2",
        "/Preset?id=3",
    ]
    assert albums[0]["title"] == "Definitely Maybe"
    assert albums[0]["subtitle"] == "Oasis"
    assert albums[0]["browse_key"].startswith("LocalMusic:MG/LocalMusic-Album?")
    assert albums[0]["context_key"].startswith("LocalMusic:CM/LocalMusic-Album?")
    assert [item["title"] for item in sources] == ["Bluetooth", "Library", "Albums"]


async def test_home_page_survives_failing_parts(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A player without presets or recent albums still shows its sources."""
    respond(player_api, f"{BASE}/Browse", text=ROOT)
    respond(player_api, f"{BASE}/Presets", status=500)
    respond(player_api, f"{BASE}/Albums", status=500)
    respond(player_api, f"{BASE}/ui/Home", status=500)
    respond(player_api, browse_url("LocalMusic:"), status=500)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/home", "entry_id": init_integration.entry_id}
    )
    groups = (await client.receive_json())["result"]["groups"]
    assert [group["title"] for group in groups] == ["Sources"]

    respond(player_api, f"{BASE}/Browse", status=500)
    await client.send_json_auto_id(
        {"type": "bluos_companion/home", "entry_id": init_integration.entry_id}
    )
    assert (await client.receive_json())["success"] is False


async def test_group_changes_are_pushed_to_the_open_panel(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A group made outside Home Assistant reaches the panel."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "bluos_companion/subscribe"})
    await client.receive_json()
    first = (await client.receive_json())["event"]["players"][0]
    assert first["group"] == {"name": None, "master": None, "slaves": []}

    respond(player_api, f"{BASE}/SyncStatus", text=GROUPED_SYNC_STATUS)
    respond(player_api, f"{BASE}/Status", text=status_xml(syncStat="2"))
    await init_integration.runtime_data.async_refresh()
    await hass.async_block_till_done()

    event = await client.receive_json()
    assert event["event"]["players"][0]["group"]["name"] == "Séjour+Pulse"


async def test_saved_playlist_lists_its_tracks(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A playlist saved on the player expands: empty first page, then the tracks."""
    respond(
        player_api,
        browse_url("BluOS:MG/BluOS-Playlist?playlist=Tuning"),
        text='<browse type="tracks" nextKey="tracks-10"/>',
    )
    respond(
        player_api,
        browse_url("tracks-10"),
        text="""<browse type="tracks">
  <item playURL="/Add?playnow=1&amp;file=a" autoplayURL="/Add?service=BluOS&amp;listindex=0&amp;playlist=Tuning&amp;playnow=1&amp;offset=20"
        text="Skyfall" text2="ADELE \u2022 Skyfall - Single" duration="286" image="/Artwork?service=BluOS&amp;songid=" type="track"/>
  <item playURL="/Add?playnow=1&amp;file=b" text="No album" text2="Someone" image="/Artwork?service=BluOS&amp;songid=" type="track"/>
</browse>""",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/browse",
            "entry_id": init_integration.entry_id,
            "key": "BluOS:MG/BluOS-Playlist?playlist=Tuning",
        }
    )
    result = (await client.receive_json())["result"]
    first, second = result["items"]

    assert result["next_key"] is None
    # The tracks are counted from the first one found, not from the offset of the page
    assert first["play_path"] == "/Add?service=BluOS&listindex=0&playlist=Tuning&playnow=1&offset=0"
    # The covers of a list are asked at the size they show
    assert _image_query(first["image"]) == {
        "service": "LocalMusic",
        "artist": "ADELE",
        "album": "Skyfall - Single",
        "width": "260",
    }
    assert second["image"] is None


def _image_query(url: str) -> dict[str, str]:
    """Return the player query of a proxied image URL."""
    from urllib.parse import parse_qs, urlparse

    from custom_components.bluos_companion.http import decode_image

    token = parse_qs(urlparse(url).query)["path"][0]
    return {key: values[0] for key, values in parse_qs(urlparse(decode_image(token)).query).items()}


async def test_long_lists_report_where_to_continue(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A list longer than the pages fetched at once gives the key of the next page."""
    respond(
        player_api,
        f"{BASE}/Browse",
        text='<browse nextKey="more"><item text="a" type="artist" browseKey="k"/></browse>',
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id, "key": "x"}
    )
    assert (await client.receive_json())["result"]["next_key"] == "more"


async def test_playlist_actions_come_from_the_player(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Play, shuffle and queue actions are offered, deleting is not."""
    respond(
        player_api,
        browse_url("BluOS:CM/BluOS-Playlist?playlist=Tuning"),
        text="""<browse type="contextMenu">
  <item actionURL="/Add?clear=0&amp;playlist=Tuning&amp;playnow=1&amp;service=BluOS&amp;shuffle=0" text="Play now" type="add-now"/>
  <item actionURL="/Add?playlist=Tuning&amp;playnow=-1&amp;service=BluOS&amp;where=last" text="Add last" type="add-last"/>
  <item actionURL="/Delete?name=Tuning&amp;service=BluOS" text="Delete" type="delete"/>
</browse>""",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/actions",
            "entry_id": init_integration.entry_id,
            "key": "BluOS:CM/BluOS-Playlist?playlist=Tuning",
        }
    )
    actions = (await client.receive_json())["result"]["actions"]
    assert [action["title"] for action in actions] == ["Play now", "Add last"]


async def test_playlist_covers_use_the_first_track_and_are_cached(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The cover of a playlist is the one of its first track, read once."""
    key = "BluOS:MG/BluOS-Playlist?playlist=Tuning"
    respond(player_api, browse_url(key), text='<browse nextKey="tracks"/>')
    respond(
        player_api,
        browse_url("tracks"),
        text='''<browse><item playURL="/Add?a" text="Skyfall" text2="ADELE \u2022 Skyfall - Single"
        image="/Artwork?service=BluOS&amp;songid=" type="track"/></browse>''',
    )
    client = await hass_ws_client(hass)
    request = {
        "type": "bluos_companion/playlist_covers",
        "entry_id": init_integration.entry_id,
        "keys": [key, "LocalMusic:other", "BluOS:MG/BluOS-Playlist?playlist=Empty"],
    }
    respond(player_api, browse_url("BluOS:MG/BluOS-Playlist?playlist=Empty"), text="<browse/>")

    await client.send_json_auto_id(request)
    covers = (await client.receive_json())["result"]["covers"]
    assert set(covers) == {key, "BluOS:MG/BluOS-Playlist?playlist=Empty"}
    assert _image_query(covers[key])["album"] == "Skyfall - Single"
    assert covers["BluOS:MG/BluOS-Playlist?playlist=Empty"] is None

    player_api.mock_calls.clear()
    await client.send_json_auto_id(request)
    assert (await client.receive_json())["result"]["covers"].keys() == covers.keys()
    assert calls(player_api) == []


async def test_home_page_lists_the_saved_playlists(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The saved playlists are a row of the home page, expandable, covers come later."""
    respond(player_api, f"{BASE}/Browse", text=ROOT)
    respond(
        player_api,
        browse_url("BluOS:"),
        text="""<browse type="playlists">
  <item browseKey="BluOS:MG/BluOS-Playlist?playlist=Tuning" contextMenuKey="BluOS:CM/BluOS-Playlist?playlist=Tuning"
        playURL="/Load?service=BluOS&amp;name=Tuning" text="Tuning" type="playlist"></item>
</browse>""",
    )
    client = await hass_ws_client(hass)

    async def home() -> list[dict]:
        await client.send_json_auto_id(
            {"type": "bluos_companion/home", "entry_id": init_integration.entry_id}
        )
        return (await client.receive_json())["result"]["groups"]

    groups = await home()
    [row] = [group for group in groups if group["title"] == "Playlists"]
    [tile] = row["items"]
    assert (tile["type"], tile["title"], tile["image"]) == ("playlist", "Tuning", None)
    assert tile["browse_key"] == "BluOS:MG/BluOS-Playlist?playlist=Tuning"
    assert tile["context_key"].startswith("BluOS:CM/")
    assert tile["play_path"] == "/Load?service=BluOS&name=Tuning"

    hass.config_entries.async_update_entry(
        init_integration, options={"hidden_services": ["BluOS:"]}
    )
    assert "Playlists" not in [group["title"] for group in await home()]


async def test_a_preset_loading_a_playlist_gets_its_cover(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A preset without an image of its own that loads a saved playlist shows its cover."""
    respond(
        player_api,
        f"{BASE}/Presets",
        text="""<presets prid="0">
  <preset id="1" name="Relaxing" url="/Load?name=Relaxing"></preset>
  <preset id="2" name="Own image" url="/Load?name=Relaxing" image="https://cdn.example/x.png"></preset>
  <preset id="3" name="Nothing" url="TuneIn:s1"></preset>
</presets>""",
    )
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": "bluos_companion/presets", "entry_id": init_integration.entry_id}
    )
    presets = (await client.receive_json())["result"]["presets"]

    assert _image_query(presets[0]["image"])["album"] == "Skyfall - Single"
    assert presets[1]["image"] == "https://cdn.example/x.png"
    assert presets[2]["image"] is None


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "Show more"),
        ("fr", "Afficher plus"),
        ("fr-CH", "Afficher plus"),
        ("de", "Mehr anzeigen"),
        ("xx", "Show more"),
    ],
)
async def test_panel_texts_come_in_the_language(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    language: str,
    expected: str,
) -> None:
    """The panel and the cards get their texts for the language of the user."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "bluos_companion/translations", "language": language})
    strings = (await client.receive_json())["result"]["strings"]
    assert strings["show_more"] == expected
    assert strings["saved"].endswith("{name}")


async def test_home_library_row_follows_the_hidden_services_and_the_language(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The library row is titled and named in the language, and hidden with the library."""
    respond(player_api, f"{BASE}/Browse", text=ROOT)
    respond(player_api, browse_url("LocalMusic:"), text=LIBRARY_MENU)
    hass.config.language = "de"
    client = await hass_ws_client(hass)

    async def row() -> dict | None:
        await client.send_json_auto_id(
            {"type": "bluos_companion/home", "entry_id": init_integration.entry_id}
        )
        groups = (await client.receive_json())["result"]["groups"]
        return next((group for group in groups if group["title"] == "Bibliothek"), None)

    library = await row()
    assert [item["title"] for item in library["items"]] == ["Künstler", "Alben", "Favoriten"]

    hass.config_entries.async_update_entry(
        init_integration, options={"hidden_services": ["LocalMusic:"]}
    )
    assert await row() is None


async def test_landing_gives_the_first_entries_of_each_list_of_a_genre(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A genre shows songs, artists and albums, a few of each, the lists coming by letters."""
    respond(
        player_api,
        browse_url("LocalMusic:MG/Genres?genre=Rock"),
        text="""<browse type="menu">
  <item browseKey="LocalMusic:bySection:Album/albums" text="Albums" type="link"/>
  <item browseKey="LocalMusic:bySection:Song/songs" text="Songs" type="link"/>
  <item browseKey="LocalMusic:bySection:Artist/artists" text="Artists" type="link"/>
  <item browseKey="LocalMusic:bySection:Composer/composers" text="Composers" type="link"/>
</browse>""",
    )
    for kind, key in (("Album", "albums"), ("Song", "songs"), ("Artist", "artists")):
        respond(
            player_api,
            browse_url(f"LocalMusic:bySection:{kind}/{key}"),
            text=(
                '<browse type="sections">'
                f'<item browseKey="LocalMusic:S:{kind}/{key}&amp;limit=50&amp;section=%23" text="#" text2="0" type="section"/>'
                f'<item browseKey="LocalMusic:S:{kind}/{key}&amp;limit=50&amp;section=A" text="A" text2="2" type="section"/>'
                "</browse>"
            ),
        )
    respond(
        player_api,
        browse_url("LocalMusic:bySection:Composer/composers"),
        text='<browse type="sections"><item browseKey="c0" text="#" text2="0" type="section"/></browse>',
    )
    respond(
        player_api,
        browse_url("LocalMusic:S:Album/albums&limit=12&section=A"),
        text='<browse><item browseKey="a1" text="Abbey Road" text2="The Beatles" type="album"/></browse>',
    )
    respond(
        player_api,
        browse_url("LocalMusic:S:Song/songs&limit=5&section=A"),
        text="""<browse>
  <item playURL="/Add?playnow=1&amp;file=a" text="All Right Now" text2="Free • Fire and Water" type="track"/>
</browse>""",
    )
    respond(
        player_api,
        browse_url("LocalMusic:S:Artist/artists&limit=5&section=A"),
        text='<browse><item browseKey="ar1" text="AC/DC" type="artist"/></browse>',
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/landing",
            "entry_id": init_integration.entry_id,
            "key": "LocalMusic:MG/Genres?genre=Rock",
        }
    )
    sections = (await client.receive_json())["result"]["sections"]

    assert [section["kind"] for section in sections] == ["songs", "artists", "albums", "composers"]
    assert [item["title"] for item in sections[0]["items"]] == ["All Right Now"]
    assert [item["title"] for item in sections[1]["items"]] == ["AC/DC"]
    assert [item["title"] for item in sections[2]["items"]] == ["Abbey Road"]
    assert sections[3]["items"] == []
    assert sections[2]["browse_key"] == "LocalMusic:bySection:Album/albums"


@pytest.mark.parametrize(
    ("menu", "kinds"),
    [
        (
            '<item browseKey="AppleMusic:Song/%2FSongs%3Fartistid=1&amp;service=AppleMusic" text="Top Tracks" type="link"/>'
            '<item browseKey="AppleMusic:Album/%2FAlbums%3Fartistid=1&amp;service=AppleMusic" text="Albums" type="link"/>',
            ["albums", "songs"],
        ),
        (
            '<item browseKey="AppleMusic:Album/%2FAlbums%3Fartistid=1&amp;service=AppleMusic" text="Albums" type="link"/>'
            '<item browseKey="AppleMusic:Playlist/%2FPlaylists%3Fartistid=1&amp;service=AppleMusic" text="Playlists" type="link"/>',
            [],
        ),
    ],
)
async def test_landing_of_a_streaming_service_or_the_menu_itself(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    menu: str,
    kinds: list[str],
) -> None:
    """An artist of a streaming service gets its lists, or no cards when one has none (the panel lists the menu)."""
    respond(
        player_api,
        browse_url("AppleMusic:MG/AppleMusic-Artist?artistid=1"),
        text=f'<browse type="menu">{menu}</browse>',
    )
    for key in (
        "AppleMusic:Song/%2FSongs%3Fartistid=1&service=AppleMusic",
        "AppleMusic:Album/%2FAlbums%3Fartistid=1&service=AppleMusic",
    ):
        respond(player_api, browse_url(key), text='<browse><item browseKey="a1" text="Ne me quitte pas" type="album"/></browse>')
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/landing",
            "entry_id": init_integration.entry_id,
            "key": "AppleMusic:MG/AppleMusic-Artist?artistid=1",
        }
    )
    sections = (await client.receive_json())["result"]["sections"]

    assert [section["kind"] for section in sections] == kinds


async def test_albums_of_the_library_come_with_their_year_and_tracks(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """Every album of the library is listed with its year and number of tracks."""
    respond(
        player_api,
        browse_url("LocalMusic:bySection:Album/%2Flibrary%2Fv1%2FAlbums%3Fservice=LocalMusic"),
        text='<browse type="sections"><item browseKey="s" text="A" text2="1" type="section"/></browse>',
    )
    respond(
        player_api,
        f"{BASE}/Albums?service=LocalMusic&section=A",
        text='<albums id="7"><sections><section name="A"><album tracks="12" date="2001"><title>Abbey Road</title><art>The Beatles</art></album></section></sections></albums>',
    )
    respond(
        player_api,
        f"{BASE}/Albums?service=LocalMusic&recent=1",
        text="<albums><album><alb>Abbey Road</alb><art>The Beatles</art></album></albums>",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/albums", "entry_id": init_integration.entry_id}
    )
    result = (await client.receive_json())["result"]

    [album] = result["albums"]
    assert (album["title"], album["subtitle"], album["year"], album["tracks"]) == (
        "Abbey Road",
        "The Beatles",
        2001,
        12,
    )
    assert album["browse_key"].startswith("LocalMusic:MG/LocalMusic-Album?")
    assert result["recent"] == [["Abbey Road", "The Beatles"]]


@pytest.mark.usefixtures("init_integration")
async def test_a_cover_of_a_list_is_asked_at_its_size(hass: HomeAssistant) -> None:
    """The covers of the lists are asked of the player at the width they show, the others as they are."""
    from custom_components.bluos_companion.http import THUMB_WIDTH, async_artwork_url

    small = async_artwork_url(hass, "entry", "/Artwork?service=LocalMusic&album=x", THUMB_WIDTH)
    assert _image_query(small)["width"] == str(THUMB_WIDTH)
    full = async_artwork_url(hass, "entry", "/Artwork?service=LocalMusic&album=x")
    assert "width" not in _image_query(full)
    assert async_artwork_url(hass, "entry", "https://x/y.jpg", THUMB_WIDTH) == "https://x/y.jpg"


async def test_playlist_tracks_for_editing(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The tracks of a saved playlist come with the file that identifies them."""
    respond(
        player_api,
        f"{BASE}/Songs",
        text="<songs><song><title>Skyfall</title><art>ADELE</art><alb>Skyfall</alb><fn>/a.m4a</fn></song></songs>",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/playlist_tracks",
            "entry_id": init_integration.entry_id,
            "name": "Relaxing",
        }
    )
    response = await client.receive_json()
    assert response["result"]["items"] == [
        {"title": "Skyfall", "artist": "ADELE", "album": "Skyfall", "path": "/a.m4a"}
    ]
    assert calls(player_api)[-1] == ("/Songs", {"playlist": "Relaxing"})


async def test_playlist_save_replaces_the_playlist(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """An edited playlist is rebuilt in the new order, the old one is deleted, nothing keeps playing."""
    for command in ("Clear", "Add", "Delete", "Save", "Stop"):
        player_api.get(f"{BASE}/{command}", text="<ok/>")
    respond(player_api, f"{BASE}/Playlist", text="<playlist><length>2</length></playlist>")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/playlist_save",
            "entry_id": init_integration.entry_id,
            "name": "Relaxing",
            "paths": ["/b.m4a", "/a.m4a", "/c.m4a"],
        }
    )
    response = await client.receive_json()
    assert response["result"] == {"saved": 2, "missing": 1}
    made = [call for call in calls(player_api) if call[0] in ("/Clear", "/Add", "/Delete", "/Save", "/Stop")]
    assert [call[0] for call in made] == ["/Clear", "/Add", "/Add", "/Add", "/Delete", "/Save", "/Stop"]
    assert [call[1]["file"] for call in made if call[0] == "/Add"] == ["/b.m4a", "/a.m4a", "/c.m4a"]
    assert ("/Delete", {"name": "Relaxing", "service": "BluOS"}) in made


async def test_playlist_save_keeps_the_playlist_when_no_file_is_found(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The old playlist is not deleted when the player found none of the files."""
    for command in ("Clear", "Add", "Delete", "Save", "Stop"):
        player_api.get(f"{BASE}/{command}", text="<ok/>")
    respond(player_api, f"{BASE}/Playlist", text="<playlist><length>0</length></playlist>")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/playlist_save",
            "entry_id": init_integration.entry_id,
            "name": "Relaxing",
            "paths": ["/gone.m4a"],
        }
    )
    assert (await client.receive_json())["success"] is False
    assert "/Delete" not in [call[0] for call in calls(player_api)]
    assert "/Save" not in [call[0] for call in calls(player_api)]


async def test_playlists_are_listed_in_order(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The names of the saved playlists come sorted, to pick one."""
    respond(
        player_api,
        f"{BASE}/Playlists",
        text="<playlists><name>tuning</name><name>Par cœur</name><name>NEW</name></playlists>",
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "bluos_companion/playlists", "entry_id": init_integration.entry_id}
    )
    assert (await client.receive_json())["result"] == {"names": ["NEW", "Par cœur", "tuning"]}


@pytest.mark.parametrize(
    ("target", "query"),
    [
        ({"file": "/a.m4a"}, {"songid": "/a.m4a"}),
        ({"album": "Skyfall", "artist": "ADELE"}, {"album": "Skyfall", "artist": "ADELE"}),
        ({"position": 1}, {"songid": "/queued.m4a"}),
    ],
)
async def test_add_to_playlist(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    target: dict[str, Any],
    query: dict[str, str],
) -> None:
    """A track, an album or a track of the queue is added to the end of a playlist."""
    player_api.get(f"{BASE}/AddToPlaylist", text='<addToPlaylist service="BluOS"></addToPlaylist>')
    respond(player_api, f"{BASE}/Playlists", text="<playlists><name>NEW</name></playlists>")
    respond(
        player_api,
        f"{BASE}/Playlist",
        text='<playlist length="2"><song service="LocalMusic" id="1"><fn>/queued.m4a</fn></song></playlist>',
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/add_to_playlist",
            "entry_id": init_integration.entry_id,
            "name": "NEW",
            **target,
        }
    )
    assert (await client.receive_json())["success"]
    assert calls(player_api)[-1] == (
        "/AddToPlaylist",
        {"sourceService": "LocalMusic", "name": "NEW", **query},
    )


@pytest.mark.parametrize("target", [{}, {"album": "Skyfall"}, {"artist": "ADELE"}])
async def test_add_to_playlist_needs_something_to_add(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    target: dict[str, str],
) -> None:
    """Nothing reaches the player without a track or an album."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/add_to_playlist",
            "entry_id": init_integration.entry_id,
            "name": "NEW",
            **target,
        }
    )
    assert (await client.receive_json())["success"] is False
    assert "/AddToPlaylist" not in [call[0] for call in calls(player_api)]


async def test_add_to_playlist_creates_a_new_playlist(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """A name that no playlist has makes a new one, and only then the player is told to create it."""
    player_api.get(f"{BASE}/AddToPlaylist", text='<addToPlaylist service="BluOS"></addToPlaylist>')
    respond(player_api, f"{BASE}/Playlists", text="<playlists><name>NEW</name></playlists>")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "bluos_companion/add_to_playlist",
            "entry_id": init_integration.entry_id,
            "name": "TEST",
            "file": "/a.m4a",
        }
    )
    assert (await client.receive_json())["success"]
    assert calls(player_api)[-1] == (
        "/AddToPlaylist",
        {"sourceService": "LocalMusic", "name": "TEST", "songid": "/a.m4a", "create": "1"},
    )


@pytest.mark.parametrize(
    ("discs", "expected"),
    [
        (("1/3", "2/3"), [1, 2]),
        (("1", "2"), [1, 2]),
        (("1/1", "1/1"), [None, None]),
        (("", ""), [None, None]),
    ],
)
async def test_browse_album_gives_tracks_their_disc(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    discs: tuple[str, str],
    expected: list[int | None],
) -> None:
    """The tracks of an album of several discs carry their disc number (total ignored)."""
    key = "LocalMusic:MG/LocalMusic-Album?album=Back+To+Black&artist=Amy+Winehouse&service=LocalMusic"
    respond(
        player_api,
        browse_url(key),
        text="""<browse>
  <item type="track" text="1. Rehab" playURL="/Play?url=/Add?file=a" contextMenuKey="LocalMusic:CM/LocalMusic-Song?filename=a.m4a"/>
  <item type="track" text="1. Valerie" playURL="/Play?url=/Add?file=b" contextMenuKey="LocalMusic:CM/LocalMusic-Song?filename=b.m4a"/>
</browse>""",
    )
    respond(
        player_api,
        f"{BASE}/Songs",
        text=f"""<songs>
  <song><fn>a.m4a</fn><discno>{discs[0]}</discno></song>
  <song><fn>b.m4a</fn><discno>{discs[1]}</discno></song>
</songs>""",
    )
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id, "key": key}
    )
    items = (await client.receive_json())["result"]["items"]

    assert [item.get("disc") for item in items] == expected


async def test_browse_album_gives_movements_their_work(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
) -> None:
    """The movements of a classical work carry the work, its composer and a roman number."""
    key = "LocalMusic:MG/LocalMusic-Album?album=Mozart&artist=Pires&service=LocalMusic"
    respond(
        player_api,
        browse_url(key),
        text="""<browse>
  <item type="track" text="1. K. 595: 1. Allegro" playURL="/Play?url=/Add?file=a" contextMenuKey="LocalMusic:CM/LocalMusic-Song?filename=a.m4a"/>
  <item type="track" text="2. K. 595: 2. Larghetto" playURL="/Play?url=/Add?file=b" contextMenuKey="LocalMusic:CM/LocalMusic-Song?filename=b.m4a"/>
</browse>""",
    )
    respond(
        player_api,
        f"{BASE}/Songs",
        text="""<songs>
  <song><fn>a.m4a</fn><title>K. 595: 1. Allegro</title><composer>Mozart</composer><discno>1/1</discno></song>
  <song><fn>b.m4a</fn><title>K. 595: 2. Larghetto</title><composer>Mozart</composer><discno>1/1</discno></song>
</songs>""",
    )
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": "bluos_companion/browse", "entry_id": init_integration.entry_id, "key": key}
    )
    items = (await client.receive_json())["result"]["items"]

    assert [item["file"] for item in items] == ["a.m4a", "b.m4a"]
    assert [(i["work"], i["movement"], i["composer"]) for i in items] == [
        ("K. 595", "I. Allegro", "Mozart"),
        ("K. 595", "II. Larghetto", "Mozart"),
    ]
    assert all("disc" not in item for item in items)


WORK_ALBUM = "LocalMusic:MG/LocalMusic-Album?album=Mozart&artist=Pires&service=LocalMusic"
WORK_SONGS = """<songs>
  <song><fn>a.m4a</fn><title>K. 595: 1. Allegro</title><composer>Mozart</composer></song>
  <song><fn>b.m4a</fn><title>K. 595: 2. Larghetto</title><composer>Mozart</composer></song>
  <song><fn>c.m4a</fn><title>K. 595: 3. Allegro</title><composer>Mozart</composer></song>
  <song><fn>d.m4a</fn><title>K. 466: 1. Allegro</title><composer>Mozart</composer></song>
  <song><fn>e.m4a</fn><title>K. 466: 2. Romance</title><composer>Mozart</composer></song>
</songs>"""


def _added(player_api: AiohttpClientMocker) -> list[tuple[str, str, str, str | None]]:
    """The (file, playnow, where, clear) of each /Add made."""
    return [
        (q["file"], q["playnow"], q["where"], q.get("clear"))
        for path, q in calls(player_api)
        if path == "/Add"
    ]


@pytest.mark.parametrize(
    ("mode", "queue_length", "expected"),
    [
        (
            "now",
            4,
            [
                ("a.m4a", "1", "next", "0"),
                ("c.m4a", "-1", "next", None),
                ("b.m4a", "-1", "next", None),
            ],
        ),
        (
            "next",
            4,
            [("c.m4a", "-1", "next", None), ("b.m4a", "-1", "next", None), ("a.m4a", "-1", "next", None)],
        ),
        # Nothing in the queue: the first track added starts playing, so they go in order
        (
            "next",
            0,
            [("a.m4a", "-1", "last", None), ("b.m4a", "-1", "last", None), ("c.m4a", "-1", "last", None)],
        ),
        (
            "last",
            4,
            [("a.m4a", "-1", "last", None), ("b.m4a", "-1", "last", None), ("c.m4a", "-1", "last", None)],
        ),
    ],
)
async def test_play_work_queues_the_movements_in_order(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    mode: str,
    queue_length: int,
    expected: list[tuple[str, str, str, str | None]],
) -> None:
    """A work is played or queued as a whole, only its own movements, in their order."""
    respond(player_api, f"{BASE}/Songs", text=WORK_SONGS)
    respond(player_api, f"{BASE}/Playlist", text=f"<playlist><length>{queue_length}</length></playlist>")
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {
            "type": "bluos_companion/play_work",
            "entry_id": init_integration.entry_id,
            "key": WORK_ALBUM,
            "work": "K. 595",
            "mode": mode,
        }
    )
    response = await client.receive_json()

    assert response["success"]
    assert _added(player_api) == expected


@pytest.mark.parametrize(
    ("key", "work"),
    [
        (WORK_ALBUM, "K. 999"),
        ("LocalMusic:MG/LocalMusic-Artist?artist=Pires", "K. 595"),
    ],
)
async def test_play_work_refuses_what_is_not_a_work_of_an_album(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    init_integration: MockConfigEntry,
    player_api: AiohttpClientMocker,
    key: str,
    work: str,
) -> None:
    """An unknown work, or something that is not an album of the library, queues nothing."""
    respond(player_api, f"{BASE}/Songs", text=WORK_SONGS)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {
            "type": "bluos_companion/play_work",
            "entry_id": init_integration.entry_id,
            "key": key,
            "work": work,
            "mode": "last",
        }
    )

    assert not (await client.receive_json())["success"]
    assert not _added(player_api)

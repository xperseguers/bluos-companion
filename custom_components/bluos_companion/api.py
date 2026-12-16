"""Minimal client for the BluOS player HTTP API."""

from __future__ import annotations

import asyncio
import html
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from xml.etree import ElementTree as ET

from aiohttp import ClientConnectorError, ClientError, ClientSession, ClientTimeout

REQUEST_TIMEOUT = 20
# A player may refuse a connection for a moment (it wakes up or restarts its service): try again briefly
CONNECT_RETRIES = 2
CONNECT_RETRY_DELAY = 1
MAX_BROWSE_PAGES = 8
MAX_EMPTY_BROWSE_PAGES = 60
MAX_PLAYLIST_PAGES = 2000
POSITION_MARK = "|pos="
LIBRARY_ALBUMS_KEY = "LocalMusic:bySection:Album/%2Flibrary%2Fv1%2FAlbums%3Fservice=LocalMusic"
ALBUM_KEY_PREFIX = "LocalMusic:MG/LocalMusic-Album?"
HOME_ROWS = ("mostUsed", "recent-stations", "recent")
UI_HEADERS = {"x-sovi-schema-version": "35", "x-sovi-ui-schema-version": "7"}
MAX_QUEUE_LENGTH = 500
SLEEP_OPTIONS = (15, 30, 45, 60, 90)


class BluOSError(Exception):
    """Raised when the player cannot be reached or answers unexpectedly."""


@dataclass(frozen=True, slots=True)
class PlayerInfo:
    """Identity of a BluOS player."""

    name: str
    mac: str
    model: str
    brand: str
    version: str = ""


@dataclass(frozen=True, slots=True)
class Status:
    """Playback status of a player."""

    etag: str | None
    state: str
    title: str | None
    artist: str | None
    album: str | None
    service: str | None
    image: str | None
    volume: int
    muted: bool
    shuffle: bool
    repeat: int
    can_seek: bool
    position: int | None
    duration: int | None
    sync_stat: str | None = None
    sleep: int | None = None
    stream_url: str | None = None
    queue_id: str | None = None
    queue_position: int | None = None
    presets_id: str | None = None
    preset_name: str | None = None
    is_preset: bool = False
    can_move: bool = False
    indexing: int = 0
    service_name: str | None = None
    stream_format: str | None = None
    quality: str | None = None
    # A radio station: its name is the title, and what it has on air is a line the player gives
    # as it is (the artist and the title cannot be told apart safely)
    is_radio: bool = False
    on_air: str | None = None
    # The file of the track playing, for a track of the library
    file: str | None = None
    # The input of the player that plays (its type and number, such as bluetooth-1)
    input_type_index: str | None = None


SONG_CONTEXT_PREFIX = "LocalMusic:CM/LocalMusic-Song?"


def song_file_from_context_key(key: str) -> str | None:
    """Return the file of a track of the library from the context menu key of its list entry."""
    if not key.startswith(SONG_CONTEXT_PREFIX):
        return None
    files = parse_qs(key.removeprefix(SONG_CONTEXT_PREFIX)).get("filename")
    return files[0] if files else None


@dataclass(frozen=True, slots=True)
class AlbumSong:
    """A song of an album of the library, as the player lists it."""

    title: str
    composer: str
    disc: int | None


@dataclass(frozen=True, slots=True)
class TechnicalInfo:
    """Technical details of a file of the library."""

    file: str
    format: str
    sample_rate: str
    sample_size: str
    channels: str


@dataclass(frozen=True, slots=True)
class Member:
    """A player grouped with another one, as listed by /SyncStatus."""

    host: str
    port: int
    name: str


@dataclass(frozen=True, slots=True)
class Source:
    """An input of the player (Bluetooth, optical...), selected by its type and index."""

    name: str
    type_index: str
    url: str


@dataclass(frozen=True, slots=True)
class ExternalSource:
    """An input of an amplifier (TV, Phono...), selected by its id."""

    id: str
    name: str
    # The input the BluOS module itself is on
    is_bluos: bool = False


@dataclass(frozen=True, slots=True)
class VolumeState:
    """The own volume (0..100, -1 if fixed) and mute state of a player."""

    level: int
    muted: bool
    etag: str | None = None


@dataclass(frozen=True, slots=True)
class SyncStatus:
    """Group and input information of a player."""

    group: str | None
    master: Member | None
    slaves: tuple[Member, ...]
    external_source: str | None
    external_sources: tuple[ExternalSource, ...] = ()
    pair_secondary: bool = False

    @property
    def is_grouped(self) -> bool:
        """Return whether the player is part of a group."""
        return self.master is not None or bool(self.slaves)


@dataclass(frozen=True, slots=True)
class PlayerSetting:
    """A setting of the player (listening mode, bass, indicator brightness...)."""

    id: str
    name: str
    label: str
    kind: str
    url: str
    value: str
    options: tuple[tuple[str, str], ...] = ()
    minimum: float = 0
    maximum: float = 0
    step: float = 1
    unit: str | None = None


SETTING_KINDS = ("list", "boolean", "range")
SETTING_PAGES = ("audio", "player")


@dataclass(frozen=True, slots=True)
class QueueItem:
    """A track of the play queue."""

    id: int
    title: str
    artist: str
    album: str
    image: str | None
    # How good the audio is as the player labels it ("cd", "hd", a bitrate...), empty if it does not say
    quality: str = ""


@dataclass(frozen=True, slots=True)
class Node:
    """An entry of the BluOS browse hierarchy (section, artist, album, track...)."""

    type: str
    title: str
    subtitle: str
    browse_key: str | None
    play_path: str | None
    image: str | None
    context_key: str | None = None
    # What plays the entry alone (a track found by a search plays the rest of the results otherwise).
    play_url: str | None = None
    # The number of tracks of an album and the length of a track, in seconds, when the player says
    tracks: int | None = None
    duration: int | None = None


@dataclass(frozen=True, slots=True)
class Action:
    """An action of an item's context menu, e.g. add it to the end of the queue."""

    type: str
    title: str
    path: str


@dataclass(frozen=True, slots=True)
class BrowsePage:
    """The entries of a browse level and the key to search within its source."""

    nodes: list[Node]
    search_key: str | None
    next_key: str | None = None


@dataclass(frozen=True, slots=True)
class Album:
    """An album of the local library, identified by its URL-encoded query."""

    title: str
    artist: str
    query: str
    year: int | None = None
    tracks: int | None = None

    @classmethod
    def from_names(
        cls, title: str, artist: str, year: int | None = None, tracks: int | None = None
    ) -> Album:
        """Build an album from its title and artist."""
        return cls(title, artist, urlencode({"album": title, "artist": artist}), year, tracks)

    @property
    def browse_key(self) -> str:
        """Key to list the tracks of the album."""
        return f"LocalMusic:MG/LocalMusic-Album?{self.query}"

    @property
    def context_key(self) -> str:
        """Key to list the actions (play now, add next...) of the album."""
        return f"LocalMusic:CM/LocalMusic-Album?{self.query}"

    @property
    def image(self) -> str:
        """Player path of the cover."""
        return f"/Artwork?service=LocalMusic&{self.query}"

    @property
    def play_path(self) -> str:
        """Player path starting the album."""
        return f"/Add?playnow=1&service=LocalMusic&{self.query}"


@dataclass(frozen=True, slots=True)
class Favourite:
    """An album, an artist or a song of the library that is (or can be) a favourite."""

    kind: str
    artist: str = ""
    album: str = ""
    file: str = ""
    title: str = ""

    @property
    def key(self) -> tuple[str, ...]:
        """Return what tells it from the others: an album, an artist or a file."""
        match self.kind:
            case "album":
                return ("album", self.artist, self.album)
            case "artist":
                return ("artist", self.artist)
            case _:
                return ("song", self.file)

    @property
    def params(self) -> dict[str, str]:
        """Return what identifies it to the player."""
        match self.kind:
            case "album":
                params = {"album": self.album, "artist": self.artist}
            case "artist":
                params = {"artist": self.artist}
            case _:
                params = {"fn": self.file}
        return {**params, "service": "LocalMusic"}

    @classmethod
    def from_path(cls, path: str) -> Favourite | None:
        """Return the favourite an add or delete request of the player is about."""
        url = urlparse(path)
        if url.path not in ("/AddFavourite", "/DeleteFavourite"):
            return None
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if query.get("service") != "LocalMusic":
            return None
        if file := query.get("fn"):
            return cls("song", file=file)
        if (artist := query.get("artist")) and (album := query.get("album")):
            return cls("album", artist=artist, album=album)
        if artist := query.get("artist"):
            return cls("artist", artist=artist)
        return None


@dataclass(frozen=True, slots=True)
class Favourites:
    """The favourite albums, artists and songs of the library (the players share them)."""

    items: tuple[Favourite, ...]

    def __contains__(self, favourite: object) -> bool:
        return isinstance(favourite, Favourite) and any(
            item.key == favourite.key for item in self.items
        )


@dataclass(frozen=True, slots=True)
class PlaylistTrack:
    """A track of a playlist saved on the player, identified by its file on the music share."""

    title: str
    artist: str
    album: str
    duration: int | None
    path: str


@dataclass(frozen=True, slots=True)
class HomeItem:
    """An album, song or station of the home screen of the player."""

    kind: str
    title: str
    subtitle: str
    image: str | None
    browse_key: str | None
    play_path: str
    context_key: str | None
    # Where it comes from, as named by the player ("Library", "Amazon Music"...)
    service: str | None = None


@dataclass(frozen=True, slots=True)
class HomeRow:
    """A row of the home screen of the player, titled in the language asked."""

    id: str
    title: str
    items: list[HomeItem]


@dataclass(frozen=True, slots=True)
class Track:
    """A track of an album."""

    title: str
    artist: str
    duration: int | None
    play_path: str
    image: str | None


@dataclass(frozen=True, slots=True)
class Preset:
    """A preset of the player."""

    id: int
    name: str
    image: str | None
    url: str = ""


def _ui_query(uri: str, name: str) -> str | None:
    """Return a parameter of a URI of the player's screens (already decoded once)."""
    values = parse_qs(urlparse(uri).query).get(name)
    return values[0] if values else None


def _home_service(element: ET.Element) -> str | None:
    """Return the name of the service of an item of the home screen, from its icon."""
    match = re.search(r"/(\w+)Icon\.png", element.get("icon", ""))
    if not match:
        return None
    name = match.group(1)
    # "AmazonMusic" reads "Amazon Music", the names that are written with capitals inside stay
    return name if name in ("TuneIn", "BluOS") else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def _home_item(element: ET.Element) -> HomeItem | None:
    """Turn an item of the home screen into an album, a song or a station."""
    service = _home_service(element)
    play = element.find("playAction")
    actions = element.findall("action")
    play_uri = (play if play is not None else next(iter(actions), None))
    play_path = _ui_query(play_uri.get("URI", ""), "u") if play_uri is not None else None
    title = unquote(element.get("title", ""))
    if not title:
        return None
    browse = next((a for a in actions if a.get("type") == "browse"), None)
    target = _ui_query(browse.get("URI", ""), "url") if browse is not None else None
    query = parse_qs(urlparse(target).query) if target else {}
    if element.get("objectType") == "album" and query.get("service") == ["LocalMusic"]:
        if query.get("album") and query.get("artist"):
            album = Album.from_names(query["album"][0], query["artist"][0])
            return HomeItem(
                "album",
                album.title,
                album.artist,
                album.image,
                album.browse_key,
                album.play_path,
                album.context_key,
                service,
            )
        return None
    if not play_path:
        return None
    if element.get("objectType") == "song":
        context = element.find("contextMenu")
        params = parse_qs(urlparse(context.get("URI", "")).query) if context is not None else {}
        context_key = None
        if params.get("filename"):
            wanted = {k: params[k][0] for k in ("album", "artist", "filename", "title") if k in params}
            context_key = f"LocalMusic:CM/LocalMusic-Song?{urlencode(wanted)}"
        return HomeItem(
            "song", title, element.get("subTitle", ""), element.get("image"), None, play_path, context_key, service
        )
    if play_path.startswith("/Play?url="):
        return HomeItem("station", title, "", element.get("image"), None, play_path, None, service)
    return None


def _float(value: str | None, default: float = 0) -> float:
    """Return value as a float, default when it is not a number."""
    try:
        return float(value) if value is not None else default
    except ValueError:
        return default


def _library_context_key(item: ET.Element) -> str | None:
    """Return the key of the menu of a genre or a composer (the player gives none for them)."""
    browse_key = item.get("browseKey") or ""
    for kind, name in (("genre", "Genre"), ("composer", "Composer")):
        if item.get("type") == kind and f"?{kind}=" in browse_key:
            return f"LocalMusic:CM/LocalMusic-{name}?{browse_key.split('?', 1)[1]}"
    return None


COMPOSER_CONTEXT_PREFIX = "LocalMusic:CM/LocalMusic-Composer?"


def _composer_actions(context_key: str) -> list[Action]:
    """Play now, shuffle and add last of a composer: the player has no menu for one, but takes these."""
    composer = parse_qs(context_key.removeprefix(COMPOSER_CONTEXT_PREFIX)).get("composer", [""])[0]
    base = {"composer": composer, "service": "LocalMusic"}

    def path(**extra: str) -> str:
        return "/Add?" + urlencode({**base, **extra})

    return [
        Action("add-now", "Play now", path(playnow="1", shuffle="0")),
        Action("addAll-shuffle", "Shuffle", path(playnow="1", shuffle="1")),
        Action("addAll-last", "Add last", path(playnow="-1", where="last")),
    ]


def _add_path(kind: str, name: str, service: str, shuffle: bool) -> str:
    """Return the play path of a genre or of a saved playlist, in order or shuffled."""
    params = {kind: name, "playnow": "1", "service": service, "shuffle": "1" if shuffle else "0"}
    if not shuffle:
        params = {"clear": "0", **params}
    return f"/Add?{urlencode(sorted(params.items()))}"


def genre_play_path(genre: str, shuffle: bool = False) -> str:
    """Return the play path of a genre of the library, in order or shuffled."""
    return _add_path("genre", genre, "LocalMusic", shuffle)


def playlist_play_path(playlist: str, shuffle: bool = False) -> str:
    """Return the play path of a saved playlist, in order or shuffled."""
    return _add_path("playlist", playlist, "BluOS", shuffle)


def starts_playback(path: str) -> bool:
    """Return whether a play path starts something (adding to the queue, without playing, does not)."""
    if path.startswith("/Add?"):
        return "playnow=1" in path
    return path.startswith(("/Preset?", "/Load?", "/Play?"))


def _is_playlist_path(path: str | None) -> bool:
    return bool(path) and "service=BluOS" in path and "playlist=" in path


def _playlist_play_path(path: str | None, page_start: int) -> str | None:
    """Return the play path of a track of a saved playlist, aimed at the right track.

    The player starts playing at the offset plus the position in the page, counted in
    the tracks it can find, whereas the offset of the page it lists is not (it also
    counts the entries it cannot find), so the position of the page is used instead.
    """
    if not _is_playlist_path(path):
        return path
    return re.sub(r"(?<=[?&]offset=)\d+", str(page_start), path)


def _second_line(root: ET.Element, title: str | None) -> str | None:
    """Return the second line of a stream (what a station has on air) unless it only repeats the title."""
    line = (root.findtext("title2") or "").strip()
    # Between two songs a station sends a lone dash or nothing, and some send only digits as a placeholder
    return line if any(c.isalpha() for c in line) and line != title else None


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def album_songs_key(key: str | None) -> str | None:
    """Return the key of the song listing of an album key, which lists the same tracks.

    A player may not list a recently added album under its album key yet, while its songs are found.
    """
    if not key or not key.startswith(ALBUM_KEY_PREFIX):
        return None
    query = key.removeprefix(ALBUM_KEY_PREFIX)
    return f"LocalMusic:Song/%2Flibrary%2Fv1%2FSongs%3F{query}&service=LocalMusic"


def _action_type(item: ET.Element) -> str:
    """Type of a menu entry. The menu of an artist types "Play all" as an add at the end: it plays now."""
    kind = item.get("type", "")
    query = parse_qs(urlparse(item.get("actionURL", "")).query)
    if kind == "addAll-last" and query.get("playnow") == ["1"] and query.get("shuffle") == ["0"]:
        return "add-now"
    return kind


class BluOSClient:
    """Talk to a single BluOS player over plain HTTP."""

    def __init__(self, session: ClientSession, host: str, port: int) -> None:
        """Initialize the client."""
        self._session = session
        self._host = host
        self.base_url = f"http://{host}:{port}"
        # The albums of the library, kept while the library does not change
        self._albums_cache: tuple[str, list[Album]] | None = None
        # Called after a control command was accepted (the coordinator then refreshes the status)
        self.on_command: Callable[[], None] | None = None

    async def _get(
        self,
        path: str,
        params: dict[str, str] | None = None,
        timeout: float = REQUEST_TIMEOUT,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        for attempt in range(CONNECT_RETRIES + 1):
            try:
                async with self._session.get(
                    f"{self.base_url}{path}",
                    params=params,
                    headers=headers,
                    timeout=ClientTimeout(total=timeout),
                ) as response:
                    response.raise_for_status()
                    return await response.read()
            except ClientConnectorError as err:
                if attempt == CONNECT_RETRIES:
                    raise BluOSError(str(err)) from err
                await asyncio.sleep(CONNECT_RETRY_DELAY)
            except (ClientError, TimeoutError) as err:
                raise BluOSError(str(err)) from err
        raise AssertionError("unreachable")  # pragma: no cover

    async def _get_xml(
        self,
        path: str,
        params: dict[str, str] | None = None,
        timeout: float = REQUEST_TIMEOUT,
        headers: dict[str, str] | None = None,
    ) -> ET.Element:
        body = await self._get(path, params, timeout, headers)
        try:
            root = ET.fromstring(body)  # noqa: S314
        except ET.ParseError as err:
            raise BluOSError("Invalid response from player") from err
        if root.tag == "error":
            raise BluOSError(root.findtext("message") or "Player returned an error")
        return root

    async def async_get_player_info(self) -> PlayerInfo:
        """Return the identity of the player."""
        root = await self._get_xml("/SyncStatus")
        if (mac := root.get("mac")) is None:
            raise BluOSError("Not a BluOS player")
        return PlayerInfo(
            name=root.get("name", mac),
            mac=mac,
            model=root.get("modelName", ""),
            brand=root.get("brand", ""),
            version=root.get("version", ""),
        )

    async def async_get_sync_status(self) -> SyncStatus:
        """Return the group and external source of the player."""
        root = await self._get_xml("/SyncStatus")
        master = root.find("master")
        external = root.find("externalSource")
        return SyncStatus(
            group=root.get("group"),
            master=(
                Member(
                    (master.text or "").strip(),
                    _int(master.get("port"), 11000),
                    master.get("name", ""),
                )
                if master is not None and (master.text or "").strip()
                else None
            ),
            slaves=tuple(
                Member(slave.get("id", ""), _int(slave.get("port"), 11000), slave.get("name", ""))
                for slave in root.findall("slave")
            ),
            external_source=external.get("name") if external is not None else None,
            pair_secondary=root.get("zoneSlave") == "true",
            external_sources=tuple(
                ExternalSource(
                    item.get("id", ""), item.get("name", ""), item.get("isBluos") == "true"
                )
                for item in (external.findall("item") if external is not None else [])
                if item.get("id")
            ),
        )

    async def async_get_status(
        self, etag: str | None = None, long_poll_timeout: int | None = None
    ) -> Status:
        """Return the playback status, optionally waiting for a change."""
        params: dict[str, str] = {}
        timeout: float = REQUEST_TIMEOUT
        if etag is not None and long_poll_timeout is not None:
            params = {"timeout": str(long_poll_timeout), "etag": etag}
            timeout = long_poll_timeout + REQUEST_TIMEOUT
        root = await self._get_xml("/Status", params, timeout)
        position = root.findtext("secs")
        duration = root.findtext("totlen")
        title = root.findtext("title1") or root.findtext("name")
        is_radio = root.findtext("serviceType") == "RadioService"
        return Status(
            etag=root.get("etag"),
            state=root.findtext("state", "stop"),
            title=title,
            artist=root.findtext("artist") or None,
            album=root.findtext("album"),
            service=root.findtext("service"),
            image=root.findtext("image"),
            volume=_int(root.findtext("volume"), -1),
            muted=root.findtext("mute") == "1",
            shuffle=root.findtext("shuffle") == "1",
            repeat=_int(root.findtext("repeat"), 2),
            can_seek=root.findtext("canSeek") == "1",
            position=_int(position) if position else None,
            duration=_int(duration) if duration else None,
            sync_stat=root.findtext("syncStat"),
            sleep=_int(root.findtext("sleep")) or None,
            stream_url=root.findtext("streamUrl"),
            queue_id=root.findtext("pid"),
            presets_id=root.findtext("prid"),
            preset_name=root.findtext("preset_name"),
            is_preset=root.findtext("is_preset") == "1",
            can_move=root.findtext("canMovePlayback") == "true",
            indexing=_int(root.findtext("indexing")),
            service_name=root.findtext("serviceName"),
            stream_format=root.findtext("streamFormat"),
            quality=root.findtext("quality"),
            is_radio=is_radio,
            on_air=_second_line(root, title) if is_radio and not root.findtext("artist") else None,
            queue_position=(
                _int(song) if (song := root.findtext("song")) is not None else None
            ),
            file=root.findtext("fn") if root.findtext("service") == "LocalMusic" else None,
            input_type_index=root.findtext("inputTypeIndex"),
        )

    async def async_browse(self, key: str | None) -> list[Node]:
        """Return all entries below a browse key (the root of all sources if None)."""
        return (await self.async_browse_page(key)).nodes

    async def async_browse_page(
        self,
        key: str | None,
        query: str | None = None,
        max_pages: int = MAX_BROWSE_PAGES,
    ) -> BrowsePage:
        """Return the entries below a browse key, or the results of a search.

        Long listings are split in pages. The player may repeat earlier entries
        in later pages, so entries are merged in order of first appearance.
        With a query, the key is the searchKey of a source.
        """
        nodes: dict[Node, None] = {}
        search_key: str | None = None
        # The tracks of a saved playlist are numbered across the pages: the position
        # reached travels with the key of the next page
        key, _, position = key.partition(POSITION_MARK) if key else (key, "", "")
        tracks = _int(position)
        next_key: str | None = key
        fallback = album_songs_key(key)
        first = True
        useful_pages = 0
        # Pages without entries are skipped: the player answers an empty first page
        # for a saved playlist, and more for the entries it cannot find any more.
        for _ in range(max_pages + MAX_EMPTY_BROWSE_PAGES):
            params = {"key": next_key} if next_key else {}
            if query is not None and first:
                params["q"] = query
            root = await self._get_xml("/Browse", params or None)
            if first:
                search_key = root.get("searchKey")
                first = False
            found = False
            page_start = tracks
            for item in root.iter("item"):
                found = True
                tracks += _is_playlist_path(item.get("autoplayURL"))
                node = Node(
                    type=item.get("type", ""),
                    title=item.get("text", ""),
                    subtitle=item.get("text2", ""),
                    browse_key=item.get("browseKey"),
                    play_path=_playlist_play_path(item.get("autoplayURL"), page_start) or item.get("playURL"),
                    image=item.get("image"),
                    context_key=item.get("contextMenuKey") or _library_context_key(item),
                    play_url=item.get("playURL"),
                    tracks=_int(item.get("tracks")) or None,
                    duration=_int(item.get("duration")) or None,
                )
                nodes.setdefault(node, None)
            if not found and fallback:
                next_key, fallback = fallback, None
                continue
            useful_pages += found
            if not (next_key := root.get("nextKey")) or useful_pages >= max_pages:
                break
        if next_key and tracks:
            next_key += f"{POSITION_MARK}{tracks}"
        return BrowsePage(list(nodes), search_key, next_key)

    async def async_find_album(self, title: str, artist: str | None) -> Node | None:
        """Find an album of the library by its title.

        The album key needs the album artist, which differs from the track artist
        on compilations, so the album is searched and the best match is returned.
        """
        # The player's search chokes on punctuation (it finds nothing for "A-B"), so
        # search the longest word and match the exact title afterwards.
        query = max(re.findall(r"\w+", title), key=len, default=title)
        menu = await self.async_browse_page("LocalMusic:Search", query, 1)
        category = next((node for node in menu.nodes if node.title == "Albums"), None)
        if category is None or category.browse_key is None:
            return None
        albums = [
            node
            for node in (await self.async_browse_page(category.browse_key, None, 1)).nodes
            if node.type == "album" and node.browse_key and node.title == title
        ]
        for wanted in (artist, "Various Artists"):
            for node in albums:
                if node.subtitle == wanted:
                    return node
        return albums[0] if albums else None

    async def async_get_actions(self, context_key: str) -> list[Action]:
        """Return the actions (play now, shuffle, add next...) of an item."""
        if context_key.startswith(COMPOSER_CONTEXT_PREFIX):
            return _composer_actions(context_key)
        root = await self._get_xml("/Browse", {"key": context_key})
        return [
            Action(_action_type(item), item.get("text", ""), item.get("actionURL", ""))
            for item in root.iter("item")
            if item.get("actionURL")
        ]

    async def async_add_to_playlist(
        self,
        name: str,
        file: str | None = None,
        album: str | None = None,
        artist: str | None = None,
    ) -> None:
        """Add a track (its file) or a whole album of the library to the end of a saved playlist.

        A name that no playlist has yet makes a new one: the player wants to be told so, and
        refuses to "create" a playlist that exists.
        """
        params = {"sourceService": "LocalMusic", "name": name}
        if name not in await self.async_get_playlist_names():
            params["create"] = "1"
        if file:
            params["songid"] = file
        else:
            params.update(album=album or "", artist=artist or "")
        await self._get_xml("/AddToPlaylist", params)

    async def async_add_files_to_playlist(self, name: str, files: list[str]) -> None:
        """Add files of the library to the end of a saved playlist, made if it is new.

        The queue and what plays are not touched.
        """
        create = name not in await self.async_get_playlist_names()
        for file in files:
            params = {"sourceService": "LocalMusic", "name": name, "songid": file}
            if create:
                params["create"] = "1"
                create = False
            await self._get_xml("/AddToPlaylist", params)

    async def async_get_playlist_names(self) -> list[str]:
        """Return the names of the playlists saved on the player."""
        root = await self._get_xml("/Playlists", {"service": "BluOS"})
        return [name.text for name in root.iter("name") if name.text]

    async def async_get_genres(self) -> list[str]:
        """Return the genres of the music library."""
        root = await self._get_xml("/Genres", {"service": "LocalMusic"})
        return [genre.text for genre in root.iter("genre") if genre.text]

    async def async_get_favourites(self) -> Favourites:
        """Return the favourite albums, artists and songs of the library."""
        params = {"service": "LocalMusic", "category": "FAVOURITES"}
        albums = await self._get_xml("/Albums", params)
        artists = await self._get_xml("/Artists", params)
        songs = await self._get_xml("/Songs", params)
        return Favourites(
            (
                *(
                    Favourite("album", album.findtext("art", ""), album.findtext("alb", ""))
                    for album in albums.iter("album")
                ),
                *(Favourite("artist", artist.text) for artist in artists.iter("art") if artist.text),
                *(
                    Favourite(
                        "song",
                        song.findtext("art", ""),
                        song.findtext("alb", ""),
                        fn,
                        song.findtext("title", ""),
                    )
                    for song in songs.iter("song")
                    if (fn := song.findtext("fn"))
                ),
            )
        )

    async def async_set_favourite(self, favourite: Favourite, on: bool) -> None:
        """Make an album, an artist or a song a favourite, or not any more."""
        await self.async_command("/AddFavourite" if on else "/DeleteFavourite", favourite.params)

    async def async_get_artist_files(self, artist: str) -> list[str]:
        """Return the files (paths on the player) of the songs of an artist of the library."""
        root = await self._get_xml("/Songs", {"service": "LocalMusic", "artist": artist})
        return [fn for song in root.iter("song") if (fn := song.findtext("fn"))]

    async def async_get_playlist_tracks(self, name: str) -> list[PlaylistTrack]:
        """Return all the tracks of a playlist saved on the player, in order.

        The player gives a page of tracks and the link to the next page. Depending on
        the playlist the first page is empty, and so are the pages of the entries the
        player cannot find any more (moved files), so the links are followed until
        there is none left.
        """
        tracks: list[PlaylistTrack] = []
        path, params = "/Songs", {"playlist": name}
        seen: set[str] = set()
        for _ in range(MAX_PLAYLIST_PAGES):
            root = await self._get_xml(path, params)
            tracks.extend(
                PlaylistTrack(
                    title=song.findtext("title", ""),
                    artist=song.findtext("art", ""),
                    album=song.findtext("alb", ""),
                    duration=_int(song.findtext("time")) or None,
                    path=song.findtext("fn", ""),
                )
                for song in root.iter("song")
                if song.findtext("fn")
            )
            link = root.findtext("nextlink")
            if not link or link in seen:
                break
            seen.add(link)
            target = urlparse(link)
            path = target.path
            params = {key: values[0] for key, values in parse_qs(target.query).items()}
        return tracks

    async def async_get_home(self, language: str = "en") -> list[HomeRow]:
        """Return the recently played, recent stations and most used rows of the player."""
        root = await self._get_xml(
            "/ui/Home",
            headers={**UI_HEADERS, "Accept-Language": language},
        )
        rows = []
        for row in root.iter("row"):
            if row.get("id") not in HOME_ROWS:
                continue
            items = [item for child in row if (item := _home_item(child))]
            if items:
                rows.append(HomeRow(row.get("id", ""), row.get("title", ""), items))
        return rows

    async def async_clear_history(self, stations: bool = False, played: bool = False) -> None:
        """Clear the list of recent stations and/or of what was recently played."""
        for name, wanted in (("stations", stations), ("queued", played)):
            if wanted:
                await self._get("/ui/clearUsageHistory", {name: "1"}, headers=UI_HEADERS)

    async def async_get_recent_albums(self) -> list[Album]:
        """Return the most recently added albums of the library."""
        root = await self._get_xml("/Albums", {"service": "LocalMusic", "recent": "1"})
        return [
            Album.from_names(album.findtext("alb", ""), album.findtext("art", ""))
            for album in root.iter("album")
        ]

    async def async_get_library_albums(self) -> list[Album]:
        """Return every album of the library, section by section (A, B, ... #).

        The albums come with their year and number of tracks. The answer is kept
        while the library does not change (the player numbers its versions).
        """
        albums: dict[Album, None] = {}
        for index, section in enumerate(await self.async_browse(LIBRARY_ALBUMS_KEY)):
            root = await self._get_xml(
                "/Albums", {"service": "LocalMusic", "section": section.title}
            )
            if index == 0:
                version = root.get("id")
                if version and self._albums_cache and self._albums_cache[0] == version:
                    return list(self._albums_cache[1])
            for album in root.iter("album"):
                if title := album.findtext("title"):
                    found = Album.from_names(
                        title,
                        album.findtext("art", ""),
                        _int(album.get("date")) or None,
                        _int(album.get("tracks")) or None,
                    )
                    albums.setdefault(found, None)
            if index == 0 and version:
                self._albums_cache = (version, [])
        result = list(albums)
        if self._albums_cache is not None:
            self._albums_cache = (self._albums_cache[0], result)
        return result

    async def async_get_album_songs(self, album_query: str) -> dict[str, AlbumSong]:
        """Return the songs of an album by file."""
        params = {k: v[0] for k, v in parse_qs(album_query).items()}
        params["service"] = "LocalMusic"
        root = await self._get_xml("/Songs", params)
        songs = {}
        for song in root.iter("song"):
            if not (file := song.findtext("fn")):
                continue
            number = (song.findtext("discno") or "").split("/")[0].strip()
            songs[file] = AlbumSong(
                song.findtext("title", ""),
                song.findtext("composer", ""),
                int(number) if number.isdigit() and int(number) > 0 else None,
            )
        return songs

    async def async_get_tracks(self, album_key: str) -> list[Track]:
        """Return the tracks of an album."""
        root = await self._get_xml("/Browse", {"key": album_key})
        if (fallback := album_songs_key(album_key)) and root.find("item") is None:
            root = await self._get_xml("/Browse", {"key": fallback})
        return [
            Track(
                title=item.get("text", ""),
                artist=item.get("text2", ""),
                duration=_int(item.get("duration")) or None,
                play_path=play_path,
                image=item.get("image"),
            )
            for item in root.iter("item")
            if item.get("type") == "track"
            and (play_path := item.get("autoplayURL") or item.get("playURL"))
        ]

    async def async_get_presets(self) -> list[Preset]:
        """Return the presets of the player."""
        root = await self._get_xml("/Presets")
        return [
            Preset(
                _int(item.get("id")),
                item.get("name", ""),
                item.get("image"),
                item.get("url", ""),
            )
            for item in root.iter("preset")
        ]

    async def async_get_sources(self) -> list[Source]:
        """Return the inputs that can be selected on the player."""
        root = await self._get_xml("/RadioBrowse", {"service": "Capture"})
        return [
            Source(item.get("text", ""), type_index, unquote(item.get("URL", "")))
            for item in root.iter("item")
            if (type_index := item.get("typeIndex"))
        ]

    async def async_get_queue(self) -> list[QueueItem]:
        """Return the tracks of the play queue (the first MAX_QUEUE_LENGTH)."""
        root = await self._get_xml(
            "/Playlist", {"start": "0", "end": str(MAX_QUEUE_LENGTH - 1)}
        )
        return [
            QueueItem(
                id=_int(song.get("id")),
                title=song.findtext("title", ""),
                artist=song.findtext("art", ""),
                album=song.findtext("alb", ""),
                image=song.findtext("image"),
                quality=song.findtext("quality", ""),
            )
            for song in root.iter("song")
        ]

    async def async_get_technical_info(self, file: str) -> TechnicalInfo:
        """Return the technical details (format, sample rate...) of a file of the library."""
        body = await self._get(
            "/Info", {"category": "technical", "filename": file, "service": "LocalMusic"}
        )
        # The player answers a small HTML table: file, format, sample rate, sample size, channels
        cells = [
            html.unescape(cell).strip()
            for cell in re.findall(r"<small>(.*?)</small>", body.decode(errors="replace"), re.S)
        ]
        if len(cells) != 5:
            raise BluOSError("Invalid response from player")
        return TechnicalInfo(*cells)

    async def async_get_queue_file(self, position: int) -> str | None:
        """Return the file of a track of the queue, for a track of the library."""
        root = await self._get_xml("/Playlist", {"start": str(position), "end": str(position)})
        song = root.find("song")
        return song.findtext("fn") if song is not None and song.get("service") == "LocalMusic" else None

    async def async_get_image(self, path: str) -> tuple[bytes, str]:
        """Fetch an image from the player (relative path) or a preset CDN (URL)."""
        if path.startswith(("http://", "https://")):
            url = path
        elif path.startswith("/") and not path.startswith("//"):
            url = f"{self.base_url}{path}"
        else:
            raise BluOSError(f"Not an image path: {path!r}")
        try:
            async with self._session.get(
                url, timeout=ClientTimeout(total=REQUEST_TIMEOUT)
            ) as response:
                response.raise_for_status()
                return await response.read(), response.content_type
        except (ClientError, TimeoutError) as err:
            raise BluOSError(str(err)) from err

    async def async_get_settings(self) -> dict[str, PlayerSetting]:
        """Return the list, on/off and range settings of the player, by id."""
        settings: dict[str, PlayerSetting] = {}
        for page in SETTING_PAGES:
            root = await self._get_xml(
                "/Settings", {"id": page, "schemaVersion": "36"}
            )
            for element in root.iter("setting"):
                kind = element.get("class")
                setting_id = element.get("id")
                if kind not in SETTING_KINDS or not setting_id or element.get("value") is None:
                    continue
                values = element.findall("value")
                bounds = values[0] if kind == "range" and values else None
                settings[setting_id] = PlayerSetting(
                    id=setting_id,
                    name=element.get("name", setting_id),
                    label=element.get("displayName", setting_id),
                    kind=kind,
                    url=element.get("url", "/setting"),
                    value=element.get("value", ""),
                    options=(
                        tuple(
                            (value.get("name", ""), value.get("displayName", ""))
                            for value in values
                        )
                        if kind == "list"
                        else ()
                    ),
                    minimum=_float(bounds.get("min")) if bounds is not None else 0,
                    maximum=_float(bounds.get("max")) if bounds is not None else 0,
                    step=_float(bounds.get("step"), 1) if bounds is not None else 1,
                    unit=bounds.get("units") if bounds is not None else None,
                )
        return settings

    async def async_set_setting(self, setting: PlayerSetting, value: str) -> None:
        """Change a setting of the player."""
        await self.async_command(urlparse(setting.url).path, {setting.name: value})

    async def async_reindex(self) -> None:
        """Ask the player to read its music library again."""
        await self.async_command("/Reindex")

    async def async_reboot(self) -> None:
        """Restart the player (its web server listens on the default port, not the API's)."""
        try:
            async with self._session.post(
                f"http://{self._host}/reboot",
                data={"yes": "1"},
                timeout=ClientTimeout(total=REQUEST_TIMEOUT),
            ) as response:
                response.raise_for_status()
        except (ClientError, TimeoutError) as err:
            raise BluOSError(str(err)) from err

    async def async_command(
        self, path: str, params: dict[str, str] | None = None
    ) -> None:
        """Send a control command, e.g. /Play or a play URL of a browse item."""
        await self._get(path, params)
        if self.on_command:
            self.on_command()

    async def async_play(self) -> None:
        """Start or resume playback."""
        await self.async_command("/Play")

    async def async_seek(self, position: int) -> None:
        """Seek in the current track."""
        await self.async_command("/Play", {"seek": str(position)})

    async def async_pause(self) -> None:
        """Pause playback."""
        await self.async_command("/Pause")

    async def async_stop(self) -> None:
        """Stop playback."""
        await self.async_command("/Stop")

    async def async_skip(self) -> None:
        """Go to the next track."""
        await self.async_command("/Skip")

    async def async_back(self) -> None:
        """Go to the previous track."""
        await self.async_command("/Back")

    async def async_set_volume(self, level: int) -> None:
        """Set the volume, 0..100."""
        await self.async_command("/Volume", {"level": str(level)})

    async def async_poll_volume(
        self, etag: str | None = None, long_poll_timeout: int | None = None
    ) -> VolumeState:
        """Return the own volume and mute state of the player, optionally waiting for a change.

        In a group, /Status of a secondary player reports the volume and mute state of the group.
        """
        params: dict[str, str] = {}
        timeout: float = REQUEST_TIMEOUT
        if etag is not None and long_poll_timeout is not None:
            params = {"timeout": str(long_poll_timeout), "etag": etag}
            timeout = long_poll_timeout + REQUEST_TIMEOUT
        root = await self._get_xml("/Volume", params, timeout)
        return VolumeState(_int(root.text, -1), root.get("mute") == "1", root.get("etag"))

    async def async_get_volume(self) -> tuple[int, bool]:
        """Return the own volume of the player (0..100, -1 if fixed) and its mute state."""
        volume = await self.async_poll_volume()
        return volume.level, volume.muted

    async def async_step_volume(self, delta_db: int, group: bool = False) -> None:
        """Change the volume by a number of dB, of the whole group if asked."""
        await self.async_command(
            "/Volume", {"db": str(delta_db), "tell_slaves": "1" if group else "0"}
        )

    async def async_set_mute(self, mute: bool, group: bool = False) -> None:
        """Mute or unmute the player, or all the players of its group."""
        params = {"mute": "1" if mute else "0"}
        if group:
            params["tell_slaves"] = "1"
        await self.async_command("/Volume", params)

    async def async_set_shuffle(self, shuffle: bool) -> None:
        """Enable or disable shuffle."""
        await self.async_command("/Shuffle", {"state": "1" if shuffle else "0"})

    async def async_set_repeat(self, state: int) -> None:
        """Set repeat: 0 queue, 1 track, 2 off."""
        await self.async_command("/Repeat", {"state": str(state)})

    async def async_load_preset(self, preset_id: int) -> None:
        """Load a preset."""
        await self.async_command("/Preset", {"id": str(preset_id)})

    async def async_play_queue_item(self, item_id: int) -> None:
        """Play a track of the queue."""
        await self.async_command("/Play", {"id": str(item_id)})

    async def async_clear_queue(self) -> None:
        """Remove all the tracks of the queue."""
        await self.async_command("/Clear")

    async def async_delete_queue_item(self, position: int) -> None:
        """Remove a track from the queue."""
        await self.async_command("/Delete", {"id": str(position)})

    async def async_move_queue_item(self, old: int, new: int) -> None:
        """Move a track of the queue to another position."""
        await self.async_command("/Move", {"old": str(old), "new": str(new)})

    async def async_save_queue(self, name: str) -> None:
        """Save the queue as a playlist."""
        await self.async_command("/Save", {"name": name})

    async def async_add_file(self, path: str) -> None:
        """Add a file of the music share to the end of the queue, without playing it."""
        await self.async_command(
            "/Add",
            {"file": path, "playnow": "-1", "service": "LocalMusic", "where": "last"},
        )

    async def async_add_files(self, files: list[str], mode: str) -> None:
        """Queue files of the music share in their order: `now` plays the first one at once, `next`
        puts them after the track playing, `last` at the end of the queue."""
        queue_empty = mode != "last" and await self.async_get_queue_length() == 0
        if mode == "last" or (mode == "next" and queue_empty):
            for file in files:
                await self.async_add_file(file)
            return
        base = {"service": "LocalMusic", "where": "next"}
        if mode == "now":
            await self.async_command(
                "/Add", {**base, "file": files[0], "playnow": "1", "clear": "0"}
            )
            files = files[1:]
        # Each file goes right after the track playing: the last one first keeps the order
        for file in reversed(files):
            await self.async_command("/Add", {**base, "file": file, "playnow": "-1"})

    async def async_get_queue_length(self) -> int:
        """Return the number of tracks of the queue."""
        root = await self._get_xml("/Playlist", {"length": "1"})
        return _int(root.findtext("length") or root.get("length"))

    async def async_delete_playlist(self, name: str) -> None:
        """Delete a playlist saved on the player."""
        await self.async_command("/Delete", {"name": name, "service": "BluOS"})

    async def async_select_source(self, type_index: str) -> None:
        """Switch to an input."""
        await self.async_command("/Play", {"inputTypeIndex": type_index})

    async def async_select_external_source(self, source_id: str) -> None:
        """Switch to an external input of an amplifier."""
        await self.async_command("/ExternalSource", {"id": source_id})

    async def async_move_playback(self, host: str, port: int) -> None:
        """Move what this player plays (queue, position, stream) to another player.

        The request goes to the source player, which pauses itself.
        """
        await self.async_command("/MovePlayback", {"id": host, "port": str(port)})

    async def async_add_slave(self, host: str, port: int) -> None:
        """Group another player with this one, which becomes the primary player."""
        await self.async_command("/AddSlave", {"slave": host, "port": str(port)})

    async def async_remove_slave(self, host: str, port: int) -> None:
        """Remove a secondary player from the group of this player."""
        await self.async_command("/RemoveSlave", {"slave": host, "port": str(port)})

    async def async_set_sleep(self, minutes: int) -> None:
        """Set the sleep timer to one of SLEEP_OPTIONS, 0 to turn it off.

        The player only offers a command that moves to the next value and answers
        with the new one (/Status lags behind), so it is pressed until it says so.
        """
        current = sleep_bucket((await self.async_get_status()).sleep)
        for _ in range(len(SLEEP_OPTIONS) + 1):
            if current == minutes:
                return
            root = await self._get_xml("/Sleep")
            current = sleep_bucket(_int(root.text) or None)
        raise BluOSError("Could not set the sleep timer")


def sleep_bucket(remaining: int | None) -> int:
    """Return the sleep timer option matching the minutes remaining, 0 if off."""
    if not remaining:
        return 0
    return next((option for option in SLEEP_OPTIONS if option >= remaining), SLEEP_OPTIONS[-1])

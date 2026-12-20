"""Async client for the (unofficial) Smarteefi Cloud v3 API.

Endpoint shapes follow homebridge-smarteefi-plugin 4.3.2 and other public
clients of https://www.smarteefi.com/api/v3:

* POST /user/login        {"LoginForm": {"email", "password", "app": "smarteefi"}}
                          -> {"result": "success", "access_token": "..."}
* POST /user/devices      {"UserDevice": {"access_token"}}
                          -> {"result", "switches": [{"serial", "map", "name", ...}],
                              "modules": [...], "homes": [...]}
* POST /device/getstatus  {"DeviceStatus": {"access_token", "serial", "switchmap",
                                            "statusmap": 0, "duration": 0}}
                          -> {"result", "switchmap", "statusmap",
                              "major_ecode", "minor_ecode"}
* POST /device/cachedstatus {"access_token", "devlist": [{"serial", "map"}]}
                          -> {"result", "devlist": [{"serial", "map", "statusmap"}]}
* POST /device/setstatus  {"DeviceStatus": {"access_token", "serial", "switchmap",
                                            "statusmap", "duration": 0}}
* POST /device/setdimctl  {"DimControl": {"access_token", "serial", "appliancemap",
                                          "ctlflag": 0, "value": 1..4, "duration": 0}}
                          -> {"result", "status", "value"}

major_ecode 6 means the device is offline.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from .const import (
    ALL_CHANNELS_MAP,
    COVER_NAME_KEYWORDS,
    FAN_NAME_EXCLUDE,
    FAN_NAME_KEYWORDS,
    FAN_SPEED_COUNT,
    STATUS_CONCURRENCY,
)

_LOGGER = logging.getLogger(__name__)

API_BASE = "https://www.smarteefi.com/api/v3"
REQUEST_TIMEOUT = 15
OFFLINE_ECODE = 6

_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/15.1 Safari/605.1.15"
    ),
}

class SmarteefiError(Exception):
    """Base error."""


class SmarteefiAuthError(SmarteefiError):
    """Login failed or the access token was rejected."""


class SmarteefiConnectionError(SmarteefiError):
    """Network problem, timeout, or non-JSON / HTTP error response."""


class SmarteefiApiError(SmarteefiError):
    """The API answered with result != success."""

    def __init__(
        self,
        message: str,
        *,
        major_ecode: int | None = None,
        minor_ecode: int | None = None,
    ) -> None:
        super().__init__(message)
        self.major_ecode = major_ecode
        self.minor_ecode = minor_ecode

    @property
    def device_offline(self) -> bool:
        """Return True if the error means the device is offline."""
        return self.major_ecode == OFFLINE_ECODE


# ---------------------------------------------------------------------------
# Pure helpers (no I/O) - easy to unit test
# ---------------------------------------------------------------------------


def to_int(value: Any, default: int | None = None) -> int | None:
    """Convert API numbers that may arrive as int, float or string."""
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def channel_is_on(statusmap: int | None, switch_map: int) -> bool:
    """A channel is on when its bit is set in the board statusmap."""
    if statusmap is None:
        return False
    return (statusmap & switch_map) != 0


def statusmap_for(switch_map: int, turn_on: bool) -> int:
    """statusmap to send with setstatus: the channel bit for ON, 0 for OFF."""
    return switch_map if turn_on else 0


def speed_to_percentage(speed: int | None) -> int:
    """Fan speed 1..4 -> 25/50/75/100 %."""
    if not speed or speed <= 0:
        return 0
    return min(speed, FAN_SPEED_COUNT) * (100 // FAN_SPEED_COUNT)


def percentage_to_speed(percentage: float | None) -> int:
    """HA percentage -> fan speed 1..4 (0 % -> 0)."""
    if not percentage or percentage <= 0:
        return 0
    return max(1, min(FAN_SPEED_COUNT, math.ceil(percentage / (100 / FAN_SPEED_COUNT))))


def classify_channel(name: str, type_hint: str | None = None) -> str:
    """Return 'fan', 'cover' or 'switch' for a channel.

    The v3 /user/devices listing used by public clients has no documented type
    field, so a 'type' value is honoured only if the API actually sends one;
    otherwise the name heuristic from homebridge-smarteefi-plugin is used.
    """
    hint = (type_hint or "").strip().lower()
    if hint in ("fan", "cover", "curtain"):
        return "cover" if hint == "curtain" else hint
    lower = (name or "").lower()
    if any(k in lower for k in COVER_NAME_KEYWORDS):
        return "cover"
    if any(k in lower for k in FAN_NAME_KEYWORDS) and not any(
        k in lower for k in FAN_NAME_EXCLUDE
    ):
        return "fan"
    return "switch"


@dataclass
class SmarteefiChannel:
    """One relay/channel on a Smarteefi board."""

    serial: str
    switch_map: int
    name: str
    kind: str  # switch | fan | cover
    group_id: Any = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.serial}_{self.switch_map}"


@dataclass
class SmarteefiModule:
    """A physical Smarteefi board (switchboard/plug) identified by serial."""

    serial: str
    name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def parse_devices(
    payload: dict[str, Any],
) -> tuple[list[SmarteefiChannel], dict[str, SmarteefiModule]]:
    """Parse /user/devices into channels and modules keyed by serial."""
    modules: dict[str, SmarteefiModule] = {}
    for mod in payload.get("modules") or []:
        if not isinstance(mod, dict):
            continue
        serial = str(mod.get("serial") or "").strip()
        if not serial:
            continue
        name = mod.get("devicename") or mod.get("name") or mod.get("module_name")
        modules[serial] = SmarteefiModule(serial, str(name) if name else None, mod)

    channels: list[SmarteefiChannel] = []
    seen: set[str] = set()
    for sw in payload.get("switches") or []:
        if not isinstance(sw, dict):
            continue
        serial = str(sw.get("serial") or "").strip()
        switch_map = to_int(sw.get("map"))
        if not serial or not switch_map or switch_map <= 0:
            continue
        name = str(sw.get("name") or sw.get("switchname") or f"{serial} {switch_map}").strip()
        ch = SmarteefiChannel(
            serial=serial,
            switch_map=switch_map,
            name=name,
            kind=classify_channel(name, sw.get("type")),
            group_id=sw.get("group_id"),
            raw=sw,
        )
        if ch.key in seen:
            continue
        seen.add(ch.key)
        channels.append(ch)
        modules.setdefault(serial, SmarteefiModule(serial))
    return channels, modules


def parse_cached_status(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Parse /device/cachedstatus -> {serial: {"statusmap": int|None, ...}}.

    A board can appear once per channel in devlist; the board-wide statusmap is
    the same for each, so entries are merged per serial and the largest
    statusmap seen is kept only if others are missing (they should be equal).
    """
    out: dict[str, dict[str, Any]] = {}
    for item in payload.get("devlist") or []:
        if not isinstance(item, dict):
            continue
        serial = str(item.get("serial") or "").strip()
        if not serial:
            continue
        entry = out.setdefault(serial, {"statusmap": None, "speed": None, "offline": False})
        statusmap = to_int(item.get("statusmap"))
        if statusmap is not None and entry["statusmap"] is None:
            entry["statusmap"] = statusmap
        speed = _extract_speed(item)
        if speed is not None:
            entry["speed"] = speed
        if to_int(item.get("major_ecode")) == OFFLINE_ECODE or str(
            item.get("result", "")
        ).lower() in ("offline",):
            entry["offline"] = True
    return out


def _extract_speed(item: dict[str, Any]) -> int | None:
    """Look for a fan/dimmer level if the API returns one (not documented)."""
    for key in ("dimmap", "dim_map", "speed", "value"):
        if key in item:
            val = to_int(item.get(key))
            if val is not None and 0 <= val <= FAN_SPEED_COUNT:
                return val
    return None


def parse_get_status(payload: dict[str, Any]) -> dict[str, Any]:
    """Parse /device/getstatus for one board."""
    offline = to_int(payload.get("major_ecode")) == OFFLINE_ECODE
    return {
        "statusmap": None if offline else to_int(payload.get("statusmap")),
        "speed": None if offline else _extract_speed(payload),
        "offline": offline,
    }


_SECRET_KEYS = frozenset(
    {"password", "access_token", "hatoken", "token", "email", "passwd"}
)


def _redact(body: Any) -> Any:
    if isinstance(body, dict):
        return {
            k: ("********" if str(k).lower() in _SECRET_KEYS else _redact(v))
            for k, v in body.items()
        }
    if isinstance(body, list):
        return [_redact(v) for v in body]
    return body


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class SmarteefiCloudApi:
    """Minimal async client for Smarteefi Cloud v3."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        *,
        base_url: str = API_BASE,
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._base = base_url.rstrip("/")
        self._token: str | None = None
        self._login_lock = asyncio.Lock()

    @property
    def is_logged_in(self) -> bool:
        return bool(self._token)

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"{self._base}{path}"
        _LOGGER.debug("POST %s body=%s", path, _redact(body))
        try:
            async with self._session.post(
                url,
                json=body,
                headers=_HEADERS,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as resp:
                text = await resp.text()
                if resp.status in (401, 403):
                    raise SmarteefiAuthError(f"HTTP {resp.status} from {path}")
                if resp.status != 200:
                    raise SmarteefiConnectionError(f"HTTP {resp.status} from {path}")
        except SmarteefiError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, TimeoutError) as err:
            raise SmarteefiConnectionError(f"{path}: {type(err).__name__}") from err
        try:
            data = json.loads(text) if text else {}
        except ValueError as err:
            raise SmarteefiConnectionError(f"{path}: invalid JSON response") from err
        if not isinstance(data, dict):
            raise SmarteefiConnectionError(f"{path}: unexpected response type")
        _LOGGER.debug("Response %s: %s", path, _redact(data))
        return data

    async def login(self) -> str:
        """Log in and store the access token."""
        async with self._login_lock:
            return await self._login_locked()

    async def _login_locked(self) -> str:
        data = await self._post(
            "/user/login",
            {
                "LoginForm": {
                    "email": self._email,
                    "password": self._password,
                    "app": "smarteefi",
                }
            },
        )
        token = data.get("access_token")
        if str(data.get("result", "")).lower() != "success" or not token:
            self._token = None
            raise SmarteefiAuthError(
                f"Login failed: {data.get('msg') or data.get('reason') or data.get('result')}"
            )
        self._token = str(token)
        _LOGGER.debug("Smarteefi login successful (token length %d)", len(self._token))
        return self._token

    async def _authed(
        self, path: str, build_body, *, check_result: bool = True
    ) -> dict[str, Any]:
        """Call an authenticated endpoint; re-login once if the token is rejected."""
        if not self._token:
            await self.login()
        for attempt in (1, 2):
            token_used = self._token
            try:
                data = await self._post(path, build_body(token_used))
            except SmarteefiAuthError:
                if attempt == 2:
                    raise
                await self._relogin(token_used)
                continue
            result = str(data.get("result", "")).lower()
            if result == "success":
                return data
            # An expired/invalid token is not documented precisely, so retry once
            # after a fresh login on any failure that is not "device offline".
            offline = to_int(data.get("major_ecode")) == OFFLINE_ECODE
            if attempt == 1 and not offline:
                _LOGGER.debug("%s did not succeed; logging in again and retrying once", path)
                await self._relogin(token_used)
                continue
            if not check_result:
                return data
            raise SmarteefiApiError(
                f"{path} failed: {data.get('result')} "
                f"{data.get('msg') or data.get('reason') or ''}".strip(),
                major_ecode=to_int(data.get("major_ecode")),
                minor_ecode=to_int(data.get("minor_ecode")),
            )
        raise SmarteefiAuthError(f"{path}: authentication failed after re-login")

    async def _relogin(self, stale_token: str | None) -> None:
        async with self._login_lock:
            if self._token and self._token != stale_token:
                return  # another request already refreshed it
            self._token = None
            await self._login_locked()

    async def get_devices(self) -> dict[str, Any]:
        """Return the raw /user/devices payload."""
        return await self._authed(
            "/user/devices", lambda t: {"UserDevice": {"access_token": t}}
        )

    async def get_status(
        self, serial: str, switchmap: int = ALL_CHANNELS_MAP
    ) -> dict[str, Any]:
        """Return raw /device/getstatus for one board."""
        return await self._authed(
            "/device/getstatus",
            lambda t: {
                "DeviceStatus": {
                    "access_token": t,
                    "serial": serial,
                    "switchmap": switchmap,
                    "statusmap": 0,
                    "duration": 0,
                }
            },
            check_result=False,
        )

    async def get_cached_status(
        self, channels: list[SmarteefiChannel]
    ) -> dict[str, dict[str, Any]]:
        """Return cloud-cached {serial: {statusmap, speed, offline}} for boards.

        Used only as a fallback when live /device/getstatus fails with a
        network or timeout error. Cached values can lag behind wall-switch
        toggles on Smarteefi Cloud v3.
        """
        if not channels:
            return {}
        devlist = [{"serial": c.serial, "map": c.switch_map} for c in channels]
        data = await self._authed(
            "/device/cachedstatus",
            lambda t: {"access_token": t, "devlist": devlist},
        )
        return parse_cached_status(data)

    async def async_get_live_status(
        self, channels: list[SmarteefiChannel]
    ) -> dict[str, dict[str, Any]]:
        """Poll live /device/getstatus (switchmap 255) for every board.

        Matches the maintained Homebridge clients: live status is required
        because /device/cachedstatus can return stale Cloud v3 state and
        overwrite recent Home Assistant toggles. Boards are queried
        concurrently with a bounded semaphore. /device/cachedstatus is used
        only for boards whose live call failed with a network or timeout
        error. Device-offline (major_ecode 6) does not trigger re-login.
        """
        serials = sorted({c.serial for c in channels})
        result: dict[str, dict[str, Any]] = {}
        if not serials:
            return result

        semaphore = asyncio.Semaphore(STATUS_CONCURRENCY)
        cache_fallback: list[str] = []

        async def _fetch_board(serial: str) -> None:
            async with semaphore:
                try:
                    data = await self.get_status(serial, ALL_CHANNELS_MAP)
                except SmarteefiAuthError:
                    raise
                except SmarteefiConnectionError as err:
                    _LOGGER.debug(
                        "Live getstatus failed for a board (%s); will try cachedstatus",
                        err,
                    )
                    cache_fallback.append(serial)
                    return
                except SmarteefiError as err:
                    _LOGGER.debug("Live getstatus API error for a board: %s", err)
                    result[serial] = {
                        "statusmap": None,
                        "speed": None,
                        "offline": True,
                    }
                    return

            parsed = parse_get_status(data)
            if parsed["offline"] or str(data.get("result", "")).lower() != "success":
                result[serial] = {"statusmap": None, "speed": None, "offline": True}
                return
            if parsed["statusmap"] is None:
                result[serial] = {"statusmap": None, "speed": None, "offline": True}
                return
            parsed["offline"] = False
            result[serial] = parsed

        outcomes = await asyncio.gather(
            *(_fetch_board(serial) for serial in serials),
            return_exceptions=True,
        )
        for outcome in outcomes:
            if isinstance(outcome, SmarteefiAuthError):
                raise outcome
            if isinstance(outcome, Exception):
                raise outcome

        if cache_fallback:
            fallback_channels = [c for c in channels if c.serial in cache_fallback]
            cached: dict[str, dict[str, Any]] = {}
            try:
                cached = await self.get_cached_status(fallback_channels)
            except SmarteefiAuthError:
                raise
            except SmarteefiError as err:
                _LOGGER.debug("cachedstatus fallback unavailable (%s)", err)
            for serial in cache_fallback:
                board = cached.get(serial)
                if board and board.get("statusmap") is not None:
                    result[serial] = board
                else:
                    result[serial] = {
                        "statusmap": None,
                        "speed": None,
                        "offline": True,
                    }
        return result

    async def set_status(
        self, serial: str, switchmap: int, statusmap: int
    ) -> dict[str, Any]:
        """Switch a channel (statusmap = switchmap for ON, 0 for OFF)."""
        return await self._authed(
            "/device/setstatus",
            lambda t: {
                "DeviceStatus": {
                    "access_token": t,
                    "serial": serial,
                    "switchmap": switchmap,
                    "statusmap": statusmap,
                    "duration": 0,
                }
            },
        )

    async def set_channel(self, serial: str, switch_map: int, turn_on: bool) -> dict[str, Any]:
        return await self.set_status(serial, switch_map, statusmap_for(switch_map, turn_on))

    async def set_dim_ctl(
        self, serial: str, appliancemap: int, value: int
    ) -> dict[str, Any]:
        """Set fan speed / dimmer level (value 1..4)."""
        value = max(1, min(FAN_SPEED_COUNT, int(value)))
        return await self._authed(
            "/device/setdimctl",
            lambda t: {
                "DimControl": {
                    "access_token": t,
                    "serial": serial,
                    "appliancemap": appliancemap,
                    "ctlflag": 0,
                    "value": value,
                    "duration": 0,
                }
            },
        )

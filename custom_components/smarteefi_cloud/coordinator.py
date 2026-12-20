"""Data update coordinator for Smarteefi Cloud."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    SmarteefiApiError,
    SmarteefiAuthError,
    SmarteefiChannel,
    SmarteefiCloudApi,
    SmarteefiConnectionError,
    SmarteefiError,
    SmarteefiModule,
    channel_is_on,
    parse_devices,
    to_int,
)
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    OPTIMISTIC_GRACE_SECONDS,
)

_LOGGER = logging.getLogger(__name__)

DEVICE_REFRESH_SECONDS = 3600


@dataclass
class SmarteefiData:
    """Snapshot shared with entities."""

    channels: list[SmarteefiChannel] = field(default_factory=list)
    modules: dict[str, SmarteefiModule] = field(default_factory=dict)
    boards: dict[str, dict[str, Any]] = field(default_factory=dict)


class SmarteefiCoordinator(DataUpdateCoordinator[SmarteefiData]):
    """Poll Smarteefi Cloud and run control commands."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        interval = entry.options.get(
            CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        try:
            interval = int(interval)
        except (TypeError, ValueError):
            interval = DEFAULT_SCAN_INTERVAL
        interval = max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, interval))
        init_kwargs = {
            "name": DOMAIN,
            "update_interval": timedelta(seconds=int(interval)),
        }
        try:
            # HA 2024.12+ requires an explicit config_entry; earlier releases reject it.
            super().__init__(hass, _LOGGER, config_entry=entry, **init_kwargs)
        except TypeError:
            super().__init__(hass, _LOGGER, **init_kwargs)
        self.entry = entry
        self.api = SmarteefiCloudApi(
            async_get_clientsession(hass),
            entry.data[CONF_EMAIL],
            entry.data[CONF_PASSWORD],
        )
        self._channels: list[SmarteefiChannel] = []
        self._modules: dict[str, SmarteefiModule] = {}
        self._devices_loaded_at = 0.0
        # key -> (is_on, monotonic expiry)
        self._optimistic_on: dict[str, tuple[bool, float]] = {}
        # key -> last known fan speed 0..4
        self._fan_speed: dict[str, int] = {}

    # -- polling -----------------------------------------------------------

    async def _async_setup(self) -> None:
        try:
            await self.api.login()
            await self._refresh_devices()
        except SmarteefiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SmarteefiError as err:
            raise UpdateFailed(f"Cannot reach Smarteefi Cloud: {err}") from err

    async def _refresh_devices(self) -> None:
        payload = await self.api.get_devices()
        self._channels, self._modules = parse_devices(payload)
        self._devices_loaded_at = time.monotonic()
        _LOGGER.debug(
            "Loaded %d Smarteefi channels on %d boards",
            len(self._channels),
            len(self._modules),
        )

    async def _async_update_data(self) -> SmarteefiData:
        try:
            # HA 2024.1 does not call DataUpdateCoordinator._async_setup.
            if not self.api.is_logged_in:
                await self.api.login()
            if (
                self._devices_loaded_at == 0.0
                or time.monotonic() - self._devices_loaded_at > DEVICE_REFRESH_SECONDS
            ):
                await self._refresh_devices()
            boards = await self.api.async_get_live_status(self._channels)
        except SmarteefiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SmarteefiConnectionError as err:
            raise UpdateFailed(f"Smarteefi Cloud connection error: {err}") from err
        except SmarteefiApiError as err:
            raise UpdateFailed(f"Smarteefi Cloud API error: {err}") from err

        previous = self.data.boards if self.data else {}
        for serial, board in boards.items():
            if board.get("statusmap") is None and serial in previous:
                # keep the last known state of a board that failed this round;
                # it is marked offline so its entities show unavailable
                board["statusmap"] = previous[serial].get("statusmap")

        # Drop optimistic overrides once polling has had time to catch up.
        now = time.monotonic()
        self._optimistic_on = {
            k: v for k, v in self._optimistic_on.items() if v[1] > now
        }
        return SmarteefiData(list(self._channels), dict(self._modules), boards)

    # -- state helpers -----------------------------------------------------

    def board(self, serial: str) -> dict[str, Any] | None:
        if not self.data:
            return None
        return self.data.boards.get(serial)

    def board_available(self, serial: str) -> bool:
        board = self.board(serial)
        return bool(board) and not board.get("offline") and board.get("statusmap") is not None

    def channel_is_on(self, channel: SmarteefiChannel) -> bool | None:
        opt = self._optimistic_on.get(channel.key)
        if opt and opt[1] > time.monotonic():
            return opt[0]
        board = self.board(channel.serial)
        if not board or board.get("statusmap") is None:
            return None
        return channel_is_on(to_int(board.get("statusmap")), channel.switch_map)

    def fan_speed(self, channel: SmarteefiChannel) -> int | None:
        """Last known fan speed 0..4, or None if unknown.

        Cloud getstatus does not reliably report fan speed (per the
        homebridge plugin), so the last commanded speed is preferred.
        """
        if channel.key in self._fan_speed:
            return self._fan_speed[channel.key]
        board = self.board(channel.serial)
        if board and board.get("speed") is not None:
            return to_int(board.get("speed"))
        return None

    def _set_optimistic(self, channel: SmarteefiChannel, is_on: bool) -> None:
        self._optimistic_on[channel.key] = (
            is_on,
            time.monotonic() + OPTIMISTIC_GRACE_SECONDS,
        )

    def _patch_board_bit(self, channel: SmarteefiChannel, is_on: bool) -> None:
        if not self.data:
            return
        board = self.data.boards.get(channel.serial)
        if not board or board.get("statusmap") is None:
            return
        statusmap = to_int(board["statusmap"], 0) or 0
        board["statusmap"] = (
            statusmap | channel.switch_map if is_on else statusmap & ~channel.switch_map
        )

    # -- control -----------------------------------------------------------

    async def async_set_channel(self, channel: SmarteefiChannel, turn_on: bool) -> None:
        """Turn a channel on/off, update state optimistically, then refresh."""
        try:
            await self.api.set_channel(channel.serial, channel.switch_map, turn_on)
        except SmarteefiAuthError:
            self.entry.async_start_reauth(self.hass)
            raise
        self._set_optimistic(channel, turn_on)
        self._patch_board_bit(channel, turn_on)
        if channel.kind == "fan":
            if not turn_on:
                self._fan_speed[channel.key] = 0
            elif self._fan_speed.get(channel.key) == 0:
                # speed after turning on is unknown until a speed is set
                self._fan_speed.pop(channel.key, None)
        self.async_update_listeners()
        await self.async_request_refresh()

    async def async_set_fan_speed(self, channel: SmarteefiChannel, speed: int) -> None:
        """Set fan speed 1..4 (turns the fan on first if it is off)."""
        try:
            if not self.channel_is_on(channel):
                await self.api.set_channel(channel.serial, channel.switch_map, True)
            response = await self.api.set_dim_ctl(
                channel.serial, channel.switch_map, speed
            )
        except SmarteefiAuthError:
            self.entry.async_start_reauth(self.hass)
            raise
        reported = to_int(response.get("value"))
        self._fan_speed[channel.key] = (
            reported if reported and 1 <= reported <= 4 else speed
        )
        self._set_optimistic(channel, True)
        self._patch_board_bit(channel, True)
        self.async_update_listeners()
        await self.async_request_refresh()

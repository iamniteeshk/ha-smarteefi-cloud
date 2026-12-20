"""Switch platform for Smarteefi Cloud."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SmarteefiConfigEntry, coordinator_from_entry
from .api import SmarteefiError
from .entity import SmarteefiBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmarteefiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smarteefi switches, plugs and relays."""
    coordinator = coordinator_from_entry(hass, entry)
    async_add_entities(
        SmarteefiSwitch(coordinator, ch)
        for ch in coordinator.data.channels
        if ch.kind == "switch"
    )


class SmarteefiSwitch(SmarteefiBaseEntity, SwitchEntity):
    """A Smarteefi switch/plug/relay channel."""

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.channel_is_on(self.channel)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, turn_on: bool) -> None:
        try:
            await self.coordinator.async_set_channel(self.channel, turn_on)
        except SmarteefiError as err:
            raise HomeAssistantError(
                f"Could not switch {self.channel.name}: {err}"
            ) from err

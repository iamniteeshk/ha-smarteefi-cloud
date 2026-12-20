"""Fan platform for Smarteefi Cloud (4-speed fan regulators)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SmarteefiConfigEntry, coordinator_from_entry
from .api import SmarteefiError, percentage_to_speed, speed_to_percentage
from .const import FAN_SPEED_COUNT
from .entity import SmarteefiBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmarteefiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smarteefi fan controllers."""
    coordinator = coordinator_from_entry(hass, entry)
    async_add_entities(
        SmarteefiFan(coordinator, ch)
        for ch in coordinator.data.channels
        if ch.kind == "fan"
    )


class SmarteefiFan(SmarteefiBaseEntity, FanEntity):
    """A Smarteefi fan regulator."""

    _attr_supported_features = (
        FanEntityFeature.SET_SPEED | FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
    )
    _attr_speed_count = FAN_SPEED_COUNT

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.channel_is_on(self.channel)

    @property
    def percentage(self) -> int | None:
        if self.is_on is False:
            return 0
        speed = self.coordinator.fan_speed(self.channel)
        if speed is None:
            return None
        if speed <= 0:
            return 0
        return speed_to_percentage(min(speed, FAN_SPEED_COUNT))

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        try:
            if percentage:
                await self.coordinator.async_set_fan_speed(
                    self.channel, percentage_to_speed(percentage)
                )
            else:
                await self.coordinator.async_set_channel(self.channel, True)
        except SmarteefiError as err:
            raise HomeAssistantError(f"Could not turn on {self.channel.name}: {err}") from err

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            await self.coordinator.async_set_channel(self.channel, False)
        except SmarteefiError as err:
            raise HomeAssistantError(f"Could not turn off {self.channel.name}: {err}") from err

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        speed = percentage_to_speed(percentage)
        speed = max(1, min(FAN_SPEED_COUNT, speed))
        try:
            await self.coordinator.async_set_fan_speed(self.channel, speed)
        except SmarteefiError as err:
            raise HomeAssistantError(
                f"Could not set speed of {self.channel.name}: {err}"
            ) from err

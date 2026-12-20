"""Base entity for Smarteefi Cloud."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SmarteefiChannel
from .const import DOMAIN, MANUFACTURER
from .coordinator import SmarteefiCoordinator


class SmarteefiBaseEntity(CoordinatorEntity[SmarteefiCoordinator]):
    """Common behaviour for Smarteefi channels."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SmarteefiCoordinator, channel: SmarteefiChannel) -> None:
        super().__init__(coordinator)
        self.channel = channel
        self._attr_unique_id = f"{channel.serial}_{channel.switch_map}"
        self._attr_name = channel.name
        module = coordinator.data.modules.get(channel.serial) if coordinator.data else None
        device_name = (module.name if module and module.name else None) or f"Smarteefi {channel.serial}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, channel.serial)},
            manufacturer=MANUFACTURER,
            name=device_name,
            serial_number=channel.serial,
            model=channel.serial[:3].upper() if len(channel.serial) >= 3 else None,
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.board_available(self.channel.serial)

"""The Smarteefi Cloud integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import SmarteefiCoordinator

PLATFORMS: list[Platform] = [Platform.SWITCH, Platform.FAN]

SmarteefiConfigEntry = ConfigEntry[SmarteefiCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: SmarteefiConfigEntry) -> bool:
    """Set up Smarteefi Cloud from a config entry."""
    coordinator = SmarteefiCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: SmarteefiConfigEntry) -> None:
    """Reload the entry when options (scan interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SmarteefiConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

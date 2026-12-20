"""The Smarteefi Cloud integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import SmarteefiCoordinator

PLATFORMS: list[Platform] = [Platform.SWITCH, Platform.FAN]

# ConfigEntry is generic from HA 2024.4; keep the alias unparameterised for 2024.1.
SmarteefiConfigEntry = ConfigEntry


def coordinator_from_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> SmarteefiCoordinator:
    """Return the coordinator stored on the entry (runtime_data or hass.data)."""
    try:
        runtime = entry.runtime_data
    except AttributeError:
        runtime = None
    if runtime is not None:
        return runtime
    return hass.data[DOMAIN][entry.entry_id]


def _store_coordinator(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: SmarteefiCoordinator
) -> None:
    """Keep the coordinator on the config entry, with a hass.data fallback."""
    try:
        entry.runtime_data = coordinator
    except AttributeError:
        pass
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator


async def async_setup_entry(hass: HomeAssistant, entry: SmarteefiConfigEntry) -> bool:
    """Set up Smarteefi Cloud from a config entry."""
    coordinator = SmarteefiCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    _store_coordinator(hass, entry, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: SmarteefiConfigEntry) -> None:
    """Reload the entry when options (scan interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SmarteefiConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok

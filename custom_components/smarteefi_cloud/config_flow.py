"""Config flow for Smarteefi Cloud."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import SmarteefiAuthError, SmarteefiCloudApi, SmarteefiError
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:  # Home Assistant 2024.1–2024.3
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
SCAN_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=MIN_SCAN_INTERVAL,
        max=MAX_SCAN_INTERVAL,
        step=5,
        mode=NumberSelectorMode.BOX,
        unit_of_measurement="s",
    )
)


def _clamp_scan_interval(value: Any) -> int:
    """Keep the polling interval inside the supported range."""
    try:
        interval = int(value)
    except (TypeError, ValueError):
        interval = DEFAULT_SCAN_INTERVAL
    return max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, interval))


async def _validate(hass, email: str, password: str) -> str | None:
    """Try to log in. Return an error key or None on success."""
    api = SmarteefiCloudApi(async_get_clientsession(hass), email, password)
    try:
        await api.login()
    except SmarteefiAuthError:
        return "invalid_auth"
    except SmarteefiError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error validating Smarteefi login")
        return "unknown"
    return None


class SmarteefiCloudConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI setup."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            await self.async_set_unique_id(email.lower())
            self._abort_if_unique_id_configured()
            error = await _validate(self.hass, email, user_input[CONF_PASSWORD])
            if error is None:
                return self.async_create_entry(
                    title=email,
                    data={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_SCAN_INTERVAL: _clamp_scan_interval(
                            user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                        ),
                    },
                )
            errors["base"] = error

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.EMAIL)
                ),
                vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): SCAN_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    def _reauth_entry(self) -> ConfigEntry:
        """Return the config entry being reauthenticated."""
        getter = getattr(self, "_get_reauth_entry", None)
        if callable(getter):
            return getter()
        entry_id = self.context.get("entry_id")
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None:
            raise ValueError("Reauth config entry is missing")
        return entry

    async def _async_finish_reauth(
        self, entry: ConfigEntry, password: str
    ) -> ConfigFlowResult:
        """Store the new password and reload, using helpers when present."""
        updates = {CONF_PASSWORD: password}
        helper = getattr(self, "async_update_reload_and_abort", None)
        if callable(helper):
            try:
                return helper(entry, data_updates=updates)
            except TypeError:
                return helper(entry, data={**entry.data, **updates})
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, **updates}
        )
        await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_abort(reason="reauth_successful")

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._reauth_entry()
        if user_input is not None:
            email = entry.data[CONF_EMAIL]
            error = await _validate(self.hass, email, user_input[CONF_PASSWORD])
            if error is None:
                return await self._async_finish_reauth(entry, user_input[CONF_PASSWORD])
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            errors=errors,
            description_placeholders={"email": entry.data[CONF_EMAIL]},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SmarteefiCloudOptionsFlow(config_entry)


class SmarteefiCloudOptionsFlow(OptionsFlow):
    """Change the polling interval."""

    def __init__(self, config_entry: ConfigEntry | None = None) -> None:
        # Store privately: assigning OptionsFlow.config_entry is deprecated
        # and removed in HA 2025.12, while HA 2024.1 has no such property.
        self._entry = config_entry

    def _config_entry(self) -> ConfigEntry:
        if self._entry is not None:
            return self._entry
        return self.config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SCAN_INTERVAL: _clamp_scan_interval(
                        user_input[CONF_SCAN_INTERVAL]
                    )
                }
            )
        entry = self._config_entry()
        current = entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=_clamp_scan_interval(current)
                ): SCAN_SELECTOR,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

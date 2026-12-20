"""Shared test helpers for the Smarteefi Cloud integration."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ROOT / "custom_components"
if str(COMPONENTS) not in sys.path:
    sys.path.insert(0, str(COMPONENTS))


def _install_homeassistant_stubs() -> None:
    """Allow importing the integration without a full Home Assistant install."""
    if "homeassistant.const" in sys.modules and hasattr(
        sys.modules["homeassistant.const"], "Platform"
    ):
        return

    import types

    def module(name: str, **attrs: Any) -> Any:
        mod = sys.modules.get(name) or types.ModuleType(name)
        for key, value in attrs.items():
            setattr(mod, key, value)
        sys.modules[name] = mod
        return mod

    ha = module("homeassistant")
    const = module(
        "homeassistant.const",
        CONF_EMAIL="email",
        CONF_PASSWORD="password",
        Platform=types.SimpleNamespace(SWITCH="switch", FAN="fan"),
    )
    ha.const = const

    class ConfigEntry:
        pass

    class ConfigFlow:
        def __init_subclass__(cls, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)

    class OptionsFlow:
        pass

    module(
        "homeassistant.config_entries",
        ConfigEntry=ConfigEntry,
        ConfigFlow=ConfigFlow,
        ConfigFlowResult=dict,
        OptionsFlow=OptionsFlow,
    )
    module("homeassistant.core", HomeAssistant=object, callback=lambda f: f)

    class ConfigEntryAuthFailed(Exception):
        pass

    class HomeAssistantError(Exception):
        pass

    module(
        "homeassistant.exceptions",
        ConfigEntryAuthFailed=ConfigEntryAuthFailed,
        HomeAssistantError=HomeAssistantError,
    )
    module("homeassistant.helpers")
    module(
        "homeassistant.helpers.aiohttp_client",
        async_get_clientsession=lambda hass: None,
    )

    class DataUpdateCoordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, logger, **kwargs):
            self.hass = hass
            self.logger = logger
            self.data = None

    class UpdateFailed(Exception):
        pass

    class CoordinatorEntity:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, coordinator):
            self.coordinator = coordinator

    module(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=DataUpdateCoordinator,
        UpdateFailed=UpdateFailed,
        CoordinatorEntity=CoordinatorEntity,
    )
    module("homeassistant.helpers.device_registry", DeviceInfo=dict)
    module("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
    module("homeassistant.helpers.selector", NumberSelector=object, NumberSelectorConfig=dict, NumberSelectorMode=types.SimpleNamespace(BOX="box"), TextSelector=object, TextSelectorConfig=dict, TextSelectorType=types.SimpleNamespace(PASSWORD="password", EMAIL="email"))
    module("homeassistant.components")
    module("homeassistant.components.switch", SwitchEntity=object)

    class FanEntityFeature:
        SET_SPEED = 1
        TURN_ON = 2
        TURN_OFF = 4

        def __or__(self, other):
            return self

    module(
        "homeassistant.components.fan",
        FanEntity=object,
        FanEntityFeature=FanEntityFeature(),
    )


_install_homeassistant_stubs()


class FakeResponse:
    """Minimal aiohttp-like response."""

    def __init__(self, session: FakeSession, status: int, payload: Any) -> None:
        self._session = session
        self.status = status
        self._payload = payload

    async def text(self) -> str:
        await asyncio.sleep(self._session.delay)
        if isinstance(self._payload, str):
            return self._payload
        return json.dumps(self._payload)

    async def __aenter__(self) -> FakeResponse:
        self._session.in_flight += 1
        self._session.max_in_flight = max(
            self._session.max_in_flight, self._session.in_flight
        )
        return self

    async def __aexit__(self, *args: object) -> bool:
        self._session.in_flight -= 1
        return False


class FakeSession:
    """Record POSTs and dispatch them to a handler."""

    def __init__(
        self,
        handler: Callable[[str, dict[str, Any]], Any],
        *,
        delay: float = 0.0,
    ) -> None:
        self.handler = handler
        self.delay = delay
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.in_flight = 0
        self.max_in_flight = 0

    def post(
        self,
        url: str,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: Any = None,
    ) -> FakeResponse:
        body = json or {}
        self.calls.append((url, body))
        result = self.handler(url, body)
        if isinstance(result, Exception):
            raise result
        if isinstance(result, tuple):
            status, payload = result
        else:
            status, payload = 200, result
        return FakeResponse(self, status, payload)


def channel(serial: str, switch_map: int, name: str = "Light"):
    from smarteefi_cloud.api import SmarteefiChannel

    return SmarteefiChannel(
        serial=serial, switch_map=switch_map, name=name, kind="switch"
    )

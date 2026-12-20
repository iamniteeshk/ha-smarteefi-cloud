"""Live getstatus polling, cachedstatus fallback, auth retry, and fan control."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from conftest import FakeSession, channel
from smarteefi_cloud.api import (
    SmarteefiAuthError,
    SmarteefiCloudApi,
)
from smarteefi_cloud.const import ALL_CHANNELS_MAP, STATUS_CONCURRENCY

TOKEN = "live-token-value"
PASSWORD = "super-secret-password"
EMAIL = "user@example.com"


def _login_ok() -> dict[str, Any]:
    return {"result": "success", "access_token": TOKEN}


def _paths(session: FakeSession) -> list[str]:
    return [url.rsplit("/api/v3", 1)[-1] for url, _body in session.calls]


@pytest.mark.asyncio
async def test_live_getstatus_polls_each_board_with_switchmap_255() -> None:
    boards = {
        "board-a": 5,
        "board-b": 2,
    }

    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            return _login_ok()
        if url.endswith("/device/getstatus"):
            serial = body["DeviceStatus"]["serial"]
            assert body["DeviceStatus"]["switchmap"] == ALL_CHANNELS_MAP
            assert body["DeviceStatus"]["access_token"] == TOKEN
            return {
                "result": "success",
                "switchmap": 255,
                "statusmap": boards[serial],
                "major_ecode": 0,
            }
        if url.endswith("/device/cachedstatus"):
            raise AssertionError("cachedstatus must not be used when live status works")
        raise AssertionError(f"unexpected URL {url}")

    session = FakeSession(handler)
    api = SmarteefiCloudApi(session, EMAIL, PASSWORD)
    result = await api.async_get_live_status(
        [channel("board-a", 1), channel("board-a", 4), channel("board-b", 2)]
    )

    assert result["board-a"]["statusmap"] == 5
    assert result["board-b"]["statusmap"] == 2
    assert result["board-a"]["offline"] is False
    assert _paths(session).count("/device/getstatus") == 2
    assert "/device/cachedstatus" not in _paths(session)


@pytest.mark.asyncio
async def test_cachedstatus_fallback_only_after_network_timeout() -> None:
    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            return _login_ok()
        if url.endswith("/device/getstatus"):
            serial = body["DeviceStatus"]["serial"]
            if serial == "board-live":
                return {"result": "success", "statusmap": 1, "major_ecode": 0}
            raise asyncio.TimeoutError()
        if url.endswith("/device/cachedstatus"):
            serials = {item["serial"] for item in body["devlist"]}
            assert serials == {"board-timeout"}
            return {
                "result": "success",
                "devlist": [{"serial": "board-timeout", "map": 1, "statusmap": 4}],
            }
        raise AssertionError(f"unexpected URL {url}")

    session = FakeSession(handler)
    api = SmarteefiCloudApi(session, EMAIL, PASSWORD)
    result = await api.async_get_live_status(
        [channel("board-live", 1), channel("board-timeout", 1)]
    )

    assert result["board-live"]["statusmap"] == 1
    assert result["board-timeout"]["statusmap"] == 4
    assert _paths(session).count("/device/cachedstatus") == 1


@pytest.mark.asyncio
async def test_offline_ecode_does_not_relogin_or_use_cache() -> None:
    logins = {"count": 0}

    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            logins["count"] += 1
            return _login_ok()
        if url.endswith("/device/getstatus"):
            return {
                "result": "error",
                "major_ecode": 6,
                "minor_ecode": 0,
                "statusmap": 0,
            }
        if url.endswith("/device/cachedstatus"):
            raise AssertionError("offline boards must not fall back to cachedstatus")
        raise AssertionError(f"unexpected URL {url}")

    session = FakeSession(handler)
    api = SmarteefiCloudApi(session, EMAIL, PASSWORD)
    result = await api.async_get_live_status([channel("board-off", 1)])

    assert result["board-off"]["offline"] is True
    assert result["board-off"]["statusmap"] is None
    assert logins["count"] == 1
    assert "/device/cachedstatus" not in _paths(session)


@pytest.mark.asyncio
async def test_expired_token_relogs_in_and_retries_once() -> None:
    state = {"logins": 0, "getstatus": 0}

    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            state["logins"] += 1
            return {"result": "success", "access_token": f"token-{state['logins']}"}
        if url.endswith("/device/getstatus"):
            state["getstatus"] += 1
            token = body["DeviceStatus"]["access_token"]
            if token == "token-1":
                return (401, {"result": "error", "msg": "unauthorized"})
            assert token == "token-2"
            return {"result": "success", "statusmap": 8, "major_ecode": 0}
        raise AssertionError(f"unexpected URL {url}")

    session = FakeSession(handler)
    api = SmarteefiCloudApi(session, EMAIL, PASSWORD)
    result = await api.async_get_live_status([channel("board-a", 8)])

    assert result["board-a"]["statusmap"] == 8
    assert state["logins"] == 2
    assert state["getstatus"] == 2


@pytest.mark.asyncio
async def test_http_403_also_triggers_single_relogin() -> None:
    state = {"logins": 0}

    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            state["logins"] += 1
            return {"result": "success", "access_token": f"token-{state['logins']}"}
        if url.endswith("/user/devices"):
            if body["UserDevice"]["access_token"] == "token-1":
                return (403, {"result": "error"})
            return {"result": "success", "switches": [], "modules": []}
        raise AssertionError(f"unexpected URL {url}")

    session = FakeSession(handler)
    api = SmarteefiCloudApi(session, EMAIL, PASSWORD)
    payload = await api.get_devices()
    assert payload["result"] == "success"
    assert state["logins"] == 2


@pytest.mark.asyncio
async def test_login_failure_raises_auth_error() -> None:
    def handler(url: str, body: dict[str, Any]):
        return {"result": "error", "msg": "invalid credentials"}

    api = SmarteefiCloudApi(FakeSession(handler), EMAIL, PASSWORD)
    with pytest.raises(SmarteefiAuthError):
        await api.login()


@pytest.mark.asyncio
async def test_fan_speed_control_clamps_to_1_4() -> None:
    seen: list[int] = []

    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            return _login_ok()
        if url.endswith("/device/setdimctl"):
            seen.append(body["DimControl"]["value"])
            return {"result": "success", "value": body["DimControl"]["value"]}
        raise AssertionError(f"unexpected URL {url}")

    api = SmarteefiCloudApi(FakeSession(handler), EMAIL, PASSWORD)
    await api.set_dim_ctl("board-a", 2, 0)
    await api.set_dim_ctl("board-a", 2, 3)
    await api.set_dim_ctl("board-a", 2, 9)
    assert seen == [1, 3, 4]


@pytest.mark.asyncio
async def test_live_status_bounds_concurrency() -> None:
    serials = [f"board-{i}" for i in range(8)]

    def handler(url: str, body: dict[str, Any]):
        if url.endswith("/user/login"):
            return _login_ok()
        if url.endswith("/device/getstatus"):
            return {"result": "success", "statusmap": 1, "major_ecode": 0}
        raise AssertionError(f"unexpected URL {url}")

    session = FakeSession(handler, delay=0.05)
    api = SmarteefiCloudApi(session, EMAIL, PASSWORD)
    result = await api.async_get_live_status([channel(serial, 1) for serial in serials])

    assert len(result) == 8
    assert session.max_in_flight <= STATUS_CONCURRENCY
    assert session.max_in_flight >= 2

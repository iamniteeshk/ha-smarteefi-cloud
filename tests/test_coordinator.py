"""Coordinator keeps last known state when a board goes offline."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from conftest import channel
from smarteefi_cloud.coordinator import SmarteefiCoordinator, SmarteefiData


class _Entry:
    def __init__(self) -> None:
        self.options = {}
        self.data = {
            "email": "user@example.com",
            "password": "secret",
            "scan_interval": 30,
        }
        self.entry_id = "entry-1"

    def async_start_reauth(self, hass) -> None:
        return None


@pytest.mark.asyncio
async def test_offline_board_keeps_last_statusmap_and_marks_unavailable() -> None:
    hass = MagicMock()
    coordinator = SmarteefiCoordinator(hass, _Entry())
    coordinator.api._token = "token"
    coordinator._channels = [channel("board-a", 1)]
    coordinator._modules = {}
    coordinator._devices_loaded_at = 10**12
    coordinator.data = SmarteefiData(
        channels=list(coordinator._channels),
        modules={},
        boards={"board-a": {"statusmap": 1, "speed": None, "offline": False}},
    )

    async def _live(_channels):
        return {"board-a": {"statusmap": None, "speed": None, "offline": True}}

    coordinator.api.async_get_live_status = _live  # type: ignore[method-assign]
    data = await coordinator._async_update_data()

    assert data.boards["board-a"]["statusmap"] == 1
    assert data.boards["board-a"]["offline"] is True
    coordinator.data = data
    assert coordinator.board_available("board-a") is False
    assert coordinator.channel_is_on(coordinator._channels[0]) is True

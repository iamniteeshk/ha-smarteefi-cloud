"""Bitmask, fan speed, parsing, and classification helpers."""

from __future__ import annotations

from smarteefi_cloud.api import (
    channel_is_on,
    classify_channel,
    parse_cached_status,
    parse_devices,
    parse_get_status,
    percentage_to_speed,
    speed_to_percentage,
    statusmap_for,
    to_int,
)


def test_to_int_accepts_common_api_shapes() -> None:
    assert to_int(5) == 5
    assert to_int("7") == 7
    assert to_int(" 8 ") == 8
    assert to_int(3.0) == 3
    assert to_int(None, 0) == 0
    assert to_int(True, 9) == 9
    assert to_int("nope", 1) == 1


def test_channel_is_on_uses_bitmask() -> None:
    # statusmap 5 = 0b0101 -> channels 1 and 4 are on
    assert channel_is_on(5, 1) is True
    assert channel_is_on(5, 2) is False
    assert channel_is_on(5, 4) is True
    assert channel_is_on(5, 8) is False
    assert channel_is_on(None, 1) is False
    assert channel_is_on(255, 16) is True


def test_statusmap_for_on_and_off() -> None:
    assert statusmap_for(4, True) == 4
    assert statusmap_for(4, False) == 0


def test_fan_speed_percentage_round_trip() -> None:
    assert speed_to_percentage(1) == 25
    assert speed_to_percentage(2) == 50
    assert speed_to_percentage(3) == 75
    assert speed_to_percentage(4) == 100
    assert speed_to_percentage(0) == 0
    assert speed_to_percentage(None) == 0
    assert percentage_to_speed(0) == 0
    assert percentage_to_speed(1) == 1
    assert percentage_to_speed(25) == 1
    assert percentage_to_speed(26) == 2
    assert percentage_to_speed(50) == 2
    assert percentage_to_speed(75) == 3
    assert percentage_to_speed(100) == 4
    assert percentage_to_speed(150) == 4


def test_classify_channel_names() -> None:
    assert classify_channel("Living Room Light") == "switch"
    assert classify_channel("Bedroom Fan") == "fan"
    assert classify_channel("Hall Regulator") == "fan"
    assert classify_channel("Fan Light") == "switch"
    assert classify_channel("Curtain Left") == "cover"
    assert classify_channel("Anything", "fan") == "fan"
    assert classify_channel("Anything", "curtain") == "cover"


def test_parse_devices_and_status_payloads() -> None:
    channels, modules = parse_devices(
        {
            "modules": [{"serial": "board-a", "devicename": "Hall Board"}],
            "switches": [
                {"serial": "board-a", "map": 1, "name": "Lamp"},
                {"serial": "board-a", "map": "2", "name": "Fan"},
                {"serial": "board-a", "map": 1, "name": "Lamp duplicate"},
            ],
        }
    )
    assert [ch.key for ch in channels] == ["board-a_1", "board-a_2"]
    assert channels[1].kind == "fan"
    assert modules["board-a"].name == "Hall Board"

    cached = parse_cached_status(
        {
            "devlist": [
                {"serial": "board-a", "map": 1, "statusmap": 3},
                {"serial": "board-a", "map": 2, "statusmap": 3},
            ]
        }
    )
    assert cached["board-a"]["statusmap"] == 3
    assert cached["board-a"]["offline"] is False

    live = parse_get_status({"result": "success", "statusmap": "5", "major_ecode": 0})
    assert live == {"statusmap": 5, "speed": None, "offline": False}

    offline = parse_get_status({"result": "error", "major_ecode": 6, "statusmap": 5})
    assert offline["offline"] is True
    assert offline["statusmap"] is None

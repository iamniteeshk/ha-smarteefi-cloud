"""Constants for the Smarteefi Cloud integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "smarteefi_cloud"

CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 300

MANUFACTURER: Final = "Smarteefi"

# Bitmask that asks getstatus for every channel of a board at once.
ALL_CHANNELS_MAP: Final = 255

# Cap concurrent live /device/getstatus calls so a large home cannot stampede the cloud.
STATUS_CONCURRENCY: Final = 5

FAN_SPEED_COUNT: Final = 4

# How long (seconds) an optimistic state is kept before trusting polled data again.
OPTIMISTIC_GRACE_SECONDS: Final = 8

# Name-based fan detection (same heuristic as homebridge-smarteefi-plugin 4.3.2).
FAN_NAME_KEYWORDS: Final = ("fan", "regulator")
FAN_NAME_EXCLUDE: Final = ("light",)
# Curtain controllers use the same relays but must not be exposed as switches here.
COVER_NAME_KEYWORDS: Final = ("curtain",)

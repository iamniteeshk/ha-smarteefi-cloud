"""Public packaging files stay valid JSON and advertise version 0.2.0."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "smarteefi_cloud"


def test_manifest_and_hacs_metadata() -> None:
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    translations = json.loads(
        (COMPONENT / "translations" / "en.json").read_text(encoding="utf-8")
    )

    assert manifest["domain"] == "smarteefi_cloud"
    assert manifest["version"] == "0.2.0"
    assert manifest["config_flow"] is True
    assert manifest["documentation"].startswith("https://github.com/")
    assert manifest["issue_tracker"].startswith("https://github.com/")
    assert manifest["codeowners"]
    assert hacs["name"]
    assert hacs["homeassistant"] == "2024.1.0"
    assert strings == translations


def test_scan_interval_bounds() -> None:
    from smarteefi_cloud.const import (
        DEFAULT_SCAN_INTERVAL,
        MAX_SCAN_INTERVAL,
        MIN_SCAN_INTERVAL,
    )

    assert MIN_SCAN_INTERVAL == 10
    assert DEFAULT_SCAN_INTERVAL == 30
    assert MAX_SCAN_INTERVAL == 300

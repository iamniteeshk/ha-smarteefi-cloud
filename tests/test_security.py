"""Passwords and access tokens must never appear in logs or the repository."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from conftest import FakeSession
from smarteefi_cloud.api import SmarteefiCloudApi, _redact

PASSWORD = "super-secret-password"
TOKEN = "tok_live_secret_value"
EMAIL = "owner@example.com"
ROOT = Path(__file__).resolve().parents[1]


def test_redact_masks_nested_secrets() -> None:
    redacted = _redact(
        {
            "LoginForm": {"email": EMAIL, "password": PASSWORD, "app": "smarteefi"},
            "access_token": TOKEN,
            "nested": [{"hatoken": "abc", "statusmap": 1}],
        }
    )
    dumped = str(redacted)
    assert PASSWORD not in dumped
    assert TOKEN not in dumped
    assert EMAIL not in dumped
    assert "abc" not in dumped
    assert redacted["LoginForm"]["password"] == "********"
    assert redacted["access_token"] == "********"
    assert redacted["nested"][0]["statusmap"] == 1


@pytest.mark.asyncio
async def test_login_and_status_logs_never_include_secrets(caplog: pytest.LogCaptureFixture) -> None:
    def handler(url: str, body: dict):
        if url.endswith("/user/login"):
            assert body["LoginForm"]["password"] == PASSWORD
            return {"result": "success", "access_token": TOKEN}
        if url.endswith("/device/getstatus"):
            return {"result": "success", "statusmap": 1, "major_ecode": 0}
        raise AssertionError(url)

    api = SmarteefiCloudApi(FakeSession(handler), EMAIL, PASSWORD)
    with caplog.at_level(logging.DEBUG):
        await api.login()
        await api.async_get_live_status(
            [__import__("conftest").channel("board-a", 1)]
        )

    text = caplog.text
    assert PASSWORD not in text
    assert TOKEN not in text
    assert EMAIL not in text
    assert "********" in text


def test_repository_contains_no_hardcoded_secrets_or_personal_data() -> None:
    banned_snippets = (
        PASSWORD,
        TOKEN,
        "BEGIN PRIVATE KEY",
        "AKIA",
    )
    skip_dirs = {".git", "__pycache__", ".pytest_cache", "tests"}
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.suffix.lower() not in {".py", ".json", ".md", ".txt"} and path.name not in {
            "LICENSE",
            "hacs.json",
        }:
            continue
        text = path.read_text(encoding="utf-8")
        for snippet in banned_snippets:
            assert snippet not in text, f"{path} contains banned snippet"
        if path.suffix == ".py":
            assert "@gmail." not in text.lower()
            assert "@yahoo." not in text.lower()

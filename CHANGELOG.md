# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-20

### Fixed

- Poll live `POST /device/getstatus` with `switchmap: 255` for every board so
  manual wall-switch toggles and recent Home Assistant changes stay in sync.
  Smarteefi Cloud v3 `/device/cachedstatus` can return stale cached state.
- Query boards concurrently with a bounded semaphore (5 in-flight requests).
- Use `/device/cachedstatus` only as a fallback when a live `getstatus` call
  fails with a network or timeout error.
- Treat `major_ecode == 6` (device offline) as unavailable without forcing a
  re-login, while keeping the last known channel state.

### Changed

- Lower the minimum configurable polling interval from 15 seconds to 10 seconds
  (default remains 30 seconds, maximum 300 seconds).
- Keep automatic re-login and a single retry on expired token / HTTP 401 / 403.
- Complete a security and public-readiness audit: credentials and access tokens
  are redacted from logs, and the repository contains no personal device data.

### Added

- Unit test suite covering live `getstatus` polling, `cachedstatus` fallback,
  bitmask math, fan speed control, token re-login, offline handling, and
  secret redaction.
- MIT license.

## [0.1.0] - 2026-12-20

### Added

- Initial Smarteefi Cloud v3 release for Home Assistant.
- Support for switches, plugs, relays, and 4-speed fans/regulators.
- UI config flow, reauthentication, and options flow for the polling interval.

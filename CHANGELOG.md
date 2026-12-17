# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.1] - 2026-12-17

### Changed
- Updated `README.md` badges and installation instructions from HACS to the native **Home Assistant Marketplace** (`my.home-assistant.io/redirect/marketplace_repository`).

## [1.1.0] - 2026-11-28

### Changed
- Renamed camera entity translation key to `live_2_way` (`Live 2-Way` in English, `Live 2-Wege` in German) while keeping the existing entity `unique_id` for seamless upgrades.
- Made config entry title language-neutral (reusing the linked official Ring entry title).
- Updated `tests/test_translations.py` to validate PNG headers using Python's standard library (`struct`) instead of `Pillow` so GitHub Actions CI passes out of the box.

### Added
- Full English and German localization for camera entity names, entity state attributes, and localized runtime WebRTC error messages (`exceptions`).

## [1.0.0] - 2026-11-28

### Added
- Initial release of Ring Doorbell Two-Way Audio (`ring_doorbell_2way`) for Home Assistant Core 2026.11+.
- Native `CameraEntity` exposing `CameraEntityFeature.STREAM` and `CameraEntityCapabilities(two_way_audio=True)` for the built-in Home Assistant Live Player microphone control.
- Automatic reuse of existing official Home Assistant `ring` integration authentication/session via UI Config Flow & Options Flow (`include_cameras`).
- Direct WebRTC signaling bridge via `RingWebRtcStream` with per-session tracking, stale-session replacement, answer timeout watchdog, and safe teardown (`close_webrtc_session` / `async_will_remove_from_hass`).
- Multi-section RFC 3264 SDP normalization (`m=audio` + `m=video`) and self-await close deadlock guard.
- Cached snapshot support (`async_camera_image`) that avoids opening competing sessions during active WebRTC streams.
- English and German UI translations plus Home Assistant local & HACS brand assets.

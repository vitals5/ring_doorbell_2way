"""Constants for the Ring Doorbell Two-Way Audio integration."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "ring_doorbell_2way"
RING_DOMAIN: Final = "ring"

PLATFORMS: Final[list[Platform]] = [Platform.CAMERA]

CONF_RING_ENTRY_ID: Final = "ring_entry_id"
CONF_INCLUDE_CAMERAS: Final = "include_cameras"

DEFAULT_INCLUDE_CAMERAS: Final = False

SNAPSHOT_CACHE_TTL_SECONDS: Final = 30.0
SNAPSHOT_TIMEOUT_SECONDS: Final = 8.0

WEBRTC_ANSWER_TIMEOUT_SECONDS: Final = 15.0
WEBRTC_CLOSE_TIMEOUT_SECONDS: Final = 5.0
WEBRTC_GRACEFUL_CLOSE_SEND_TIMEOUT: Final = 2.0

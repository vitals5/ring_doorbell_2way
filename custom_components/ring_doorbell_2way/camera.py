"""Camera platform providing native WebRTC two-way audio for Ring doorbells."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.camera import (
    Camera,
    CameraEntityCapabilities,
    CameraEntityFeature,
    WebRTCAnswer,
    WebRTCCandidate,
    WebRTCError,
    WebRTCSendMessage,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.translation import async_get_cached_translations
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from ring_doorbell import (
    AuthenticationError,
    RingDevices,
    RingDoorBell,
    RingError,
    RingTimeout,
)
from ring_doorbell.webrtcstream import RingWebRtcMessage, RingWebRtcStream
from webrtc_models import RTCIceCandidateInit

from .const import (
    DOMAIN,
    RING_DOMAIN,
    SNAPSHOT_CACHE_TTL_SECONDS,
    SNAPSHOT_TIMEOUT_SECONDS,
    WEBRTC_ANSWER_TIMEOUT_SECONDS,
    WEBRTC_CLOSE_TIMEOUT_SECONDS,
    WEBRTC_GRACEFUL_CLOSE_SEND_TIMEOUT,
)
from .sdp import (
    format_media_summary,
    inspect_offer_audio,
    normalize_answer_sdp,
    parse_sdp_media_summary,
)

if TYPE_CHECKING:
    from ring_doorbell import Ring

    from . import RingTwoWayConfigEntry, RingTwoWayRuntimeData

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


@dataclass(slots=True)
class _WebRTCSession:
    """State container for a single active WebRTC signaling session."""

    session_id: str
    stream: RingWebRtcStream
    send_message: WebRTCSendMessage
    offer_sdp: str
    created_at: float = field(default_factory=time.monotonic)
    answer_received: bool = False
    closed_by_client: bool = False
    closed_by_server: bool = False
    error_sent: bool = False
    answer_timeout_task: asyncio.Task[None] | None = None


def _unwrap_ring_exception(err: Exception) -> Exception:
    """Return the underlying cause when RingWebRtcStream wraps an exception."""
    if isinstance(err, RingError) and isinstance(err.__cause__, Exception):
        cause = err.__cause__
        if isinstance(cause, (AuthenticationError, RingTimeout, TimeoutError, OSError)):
            return cause
    return err


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RingTwoWayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Ring Doorbell Two-Way Audio camera entities from a config entry."""
    runtime_data = entry.runtime_data
    devices = runtime_data.devices_coordinator.data
    if devices is None:
        devices = runtime_data.ring_api.devices()

    target_devices = (
        list(devices.video_devices)
        if runtime_data.include_cameras
        else list(devices.doorbells)
    )

    _LOGGER.info(
        "Discovered %d Ring %s device(s) for two-way audio: %s",
        len(target_devices),
        "video" if runtime_data.include_cameras else "doorbell",
        ", ".join(
            f"{dev.name} (id={dev.device_api_id}, kind={dev.kind})"
            for dev in target_devices
        )
        or "none",
    )

    async_add_entities(
        [
            RingDoorbellTwoWayCamera(device, runtime_data)
            for device in target_devices
        ]
    )


class RingDoorbellTwoWayCamera(
    CoordinatorEntity[DataUpdateCoordinator[RingDevices]], Camera
):
    """Native WebRTC Camera entity with full-duplex two-way audio for Ring devices."""

    _attr_has_entity_name = True
    _attr_translation_key = "live_2_way"
    _attr_brand = "Ring"
    _attr_supported_features = CameraEntityFeature.STREAM
    _attr_camera_entity_capabilities = CameraEntityCapabilities(two_way_audio=True)

    def __init__(
        self,
        device: RingDoorBell,
        runtime_data: RingTwoWayRuntimeData,
    ) -> None:
        """Initialize the Ring two-way audio camera entity."""
        CoordinatorEntity.__init__(
            self, runtime_data.devices_coordinator, context=device.device_api_id
        )
        Camera.__init__(self)

        self._device: RingDoorBell = device
        self._device_api_id: int = device.device_api_id
        self._ring_api: Ring = runtime_data.ring_api
        self._ring_entry = runtime_data.ring_entry
        self._exception_translations: dict[str, str] = runtime_data.exception_translations

        # Keep the existing unique_id format so upgrades preserve entity registry entries.
        self._attr_unique_id = f"{DOMAIN}_{device.device_api_id}_two_way_audio"
        self._attr_model = device.model
        self._attr_device_info = DeviceInfo(
            identifiers={(RING_DOMAIN, device.device_id)},
            connections={(CONNECTION_NETWORK_MAC, device.device_id)},
            manufacturer="Ring",
            model=device.model,
            name=device.name,
        )

        self._sessions: dict[str, _WebRTCSession] = {}
        self._session_lock = asyncio.Lock()
        self._closing_tasks: set[asyncio.Task[None]] = set()

        self._snapshot_lock = asyncio.Lock()
        self._last_snapshot: bytes | None = None
        self._last_snapshot_time: float = 0.0
        self._device_available: bool = True

    @property
    @override
    def available(self) -> bool:
        """Return True if the coordinator and Ring device are available."""
        return super().available and self._device_available

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return diagnostic attributes for the camera entity."""
        return {
            "device_api_id": self._device_api_id,
            "device_kind": self._device.kind,
            "two_way_audio": True,
            "active_webrtc_sessions": len(self._sessions),
        }

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Refresh the Ring device reference when the Ring coordinator updates."""
        if self.coordinator.data is not None:
            try:
                self._device = self.coordinator.data.get_video_device(
                    self._device_api_id
                )
            except RingError:
                self._device_available = False
            else:
                self._device_available = True
                self._attr_model = self._device.model
                self.__dict__.pop("model", None)
        super()._handle_coordinator_update()

    @callback
    def _set_streaming_state(self) -> None:
        """Synchronize ``is_streaming`` with the active session registry."""
        streaming = bool(self._sessions)
        if self._attr_is_streaming == streaming:
            return
        self._attr_is_streaming = streaming
        self.__dict__.pop("is_streaming", None)
        if self.hass is not None and self.entity_id:
            self.async_write_ha_state()

    @override
    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return a snapshot image while avoiding conflicts with active streams."""
        if self._sessions:
            _LOGGER.debug(
                "Skipping snapshot for %s (%s): %d active WebRTC session(s)",
                self._device.name,
                self._device_api_id,
                len(self._sessions),
            )
            return self._last_snapshot

        now = time.monotonic()
        if (
            self._last_snapshot is not None
            and (now - self._last_snapshot_time) < SNAPSHOT_CACHE_TTL_SECONDS
        ):
            return self._last_snapshot

        async with self._snapshot_lock:
            if self._sessions:
                return self._last_snapshot

            now = time.monotonic()
            if (
                self._last_snapshot is not None
                and (now - self._last_snapshot_time) < SNAPSHOT_CACHE_TTL_SECONDS
            ):
                return self._last_snapshot

            try:
                async with asyncio.timeout(SNAPSHOT_TIMEOUT_SECONDS):
                    snapshot = await self._device.async_get_snapshot(
                        retries=3, delay=1
                    )
            except AuthenticationError as err:
                _LOGGER.warning(
                    "Authentication failed fetching snapshot for %s: %s",
                    self._device.name,
                    err,
                )
                self._ring_entry.async_start_reauth(self.hass)
            except (RingTimeout, TimeoutError) as err:
                _LOGGER.debug(
                    "Snapshot timeout for %s (%s): %s",
                    self._device.name,
                    self._device_api_id,
                    err,
                )
            except (RingError, KeyError, IndexError, ValueError, OSError) as err:
                _LOGGER.debug(
                    "Snapshot fetch failed for %s (%s): %s",
                    self._device.name,
                    self._device_api_id,
                    err,
                )
            else:
                if snapshot:
                    self._last_snapshot = snapshot
                    self._last_snapshot_time = time.monotonic()
                    _LOGGER.debug(
                        "Cached snapshot for %s (%d bytes)",
                        self._device.name,
                        len(snapshot),
                    )

        return self._last_snapshot

    @override
    async def async_handle_async_webrtc_offer(
        self, offer_sdp: str, session_id: str, send_message: WebRTCSendMessage
    ) -> None:
        """Negotiate a full-duplex WebRTC session directly with Ring."""
        offer_summary = format_media_summary(parse_sdp_media_summary(offer_sdp))
        _LOGGER.debug(
            "WebRTC offer received for %s (session=%s): %s",
            self._device.name,
            session_id,
            offer_summary,
        )
        for note in inspect_offer_audio(offer_sdp):
            _LOGGER.debug("Offer audio inspection (%s): %s", session_id, note)
        _LOGGER.debug("Full offer SDP (%s):\n%s", session_id, offer_sdp)

        async with self._session_lock:
            for existing_id in list(self._sessions):
                _LOGGER.debug(
                    "Replacing active WebRTC session %s on %s before starting %s",
                    existing_id,
                    self._device.name,
                    session_id,
                )
                await self._async_close_session(
                    existing_id, reason="replaced_by_new_session"
                )

            session = self._create_webrtc_session(
                offer_sdp=offer_sdp,
                session_id=session_id,
                send_message=send_message,
            )
            # Register before awaiting generate() so early trickle-ICE candidates
            # arriving while the ticket/WebSocket opens find the active session.
            self._sessions[session_id] = session
            self._set_streaming_state()

            timeout_coro = self._async_answer_timeout(session_id)
            if self.hass is not None:
                session.answer_timeout_task = self.hass.async_create_task(
                    timeout_coro,
                    f"ring_doorbell_2way answer timeout {self._device_api_id} {session_id}",
                )
            else:
                session.answer_timeout_task = asyncio.create_task(timeout_coro)

            try:
                await session.stream.generate(offer_sdp)
            except Exception as err:  # noqa: BLE001
                self._cancel_answer_timeout(session)
                self._pop_matching_session(session_id, session)
                self._set_streaming_state()
                self._emit_offer_error(session, err)
                session.closed_by_client = True
                await self._async_teardown_stream(
                    session.stream, session_id, reason="offer_failed"
                )
                return

            if session.closed_by_client or self._sessions.get(session_id) is not session:
                self._cancel_answer_timeout(session)
                self._set_streaming_state()
                await self._async_teardown_stream(
                    session.stream, session_id, reason="closed_during_offer"
                )

    def _create_webrtc_session(
        self,
        *,
        offer_sdp: str,
        session_id: str,
        send_message: WebRTCSendMessage,
    ) -> _WebRTCSession:
        """Build a ``RingWebRtcStream`` and bind its signaling callbacks."""
        session_holder: list[_WebRTCSession] = []

        def _on_ring_message(ring_msg: RingWebRtcMessage) -> None:
            if not session_holder:
                return
            session = session_holder[0]
            if session.closed_by_client:
                return

            if ring_msg.error_code:
                self._cancel_answer_timeout(session)
                self._pop_matching_session(session_id, session)
                self._set_streaming_state()
                if session.error_sent:
                    return
                session.error_sent = True
                error_code = str(ring_msg.error_code)
                error_msg = ring_msg.error_message or self._translate_error(
                    "webrtc_session_closed",
                    "Ring closed the WebRTC session.",
                )
                _LOGGER.warning(
                    "Ring closed WebRTC session %s for %s (code=%s): %s",
                    session_id,
                    self._device.name,
                    error_code,
                    error_msg,
                )
                send_message(WebRTCError(error_code, error_msg))
                return

            if self._sessions.get(session_id) is not session:
                return

            if ring_msg.answer:
                session.answer_received = True
                self._cancel_answer_timeout(session)
                elapsed_ms = int((time.monotonic() - session.created_at) * 1000)
                raw_summary = format_media_summary(
                    parse_sdp_media_summary(ring_msg.answer)
                )
                _LOGGER.debug(
                    "Raw Ring SDP answer for %s (%s) after %dms: %s",
                    self._device.name,
                    session_id,
                    elapsed_ms,
                    raw_summary,
                )
                _LOGGER.debug(
                    "Full raw answer SDP (%s):\n%s", session_id, ring_msg.answer
                )

                normalized_answer, adjustments, warnings = normalize_answer_sdp(
                    offer_sdp, ring_msg.answer
                )
                for adjustment in adjustments:
                    _LOGGER.debug("SDP normalization (%s): %s", session_id, adjustment)
                for warning in warnings:
                    _LOGGER.warning("SDP negotiation (%s): %s", session_id, warning)
                if adjustments:
                    _LOGGER.debug(
                        "Normalized answer SDP (%s):\n%s",
                        session_id,
                        normalized_answer,
                    )

                send_message(WebRTCAnswer(normalized_answer))
                return

            if ring_msg.candidate:
                m_line_index = (
                    ring_msg.sdp_m_line_index
                    if ring_msg.sdp_m_line_index is not None
                    else 0
                )
                _LOGGER.debug(
                    "Ring ICE candidate for %s (%s, mline=%s): %s",
                    self._device.name,
                    session_id,
                    m_line_index,
                    ring_msg.candidate,
                )
                send_message(
                    WebRTCCandidate(
                        RTCIceCandidateInit(
                            ring_msg.candidate,
                            sdp_m_line_index=m_line_index,
                        )
                    )
                )

        async def _on_ring_close() -> None:
            if not session_holder:
                return
            session = session_holder[0]
            if not session.closed_by_client:
                session.closed_by_server = True
            self._cancel_answer_timeout(session)
            self._pop_matching_session(session_id, session)
            self._set_streaming_state()
            # Guard against python-ring-doorbell's self-await bug where
            # RingWebRtcStream._close() is invoked inside its own reader task
            # and then tries to `await self.read_task`.
            if session.stream.read_task is asyncio.current_task():
                session.stream.read_task = None
            _LOGGER.debug(
                "Ring WebRTC stream %s for %s signaled close",
                session_id,
                self._device.name,
            )

        stream = RingWebRtcStream(
            self._ring_api,
            self._device_api_id,
            keep_alive_timeout=None,
            on_message_callback=_on_ring_message,
            on_close_callback=_on_ring_close,
        )
        session = _WebRTCSession(
            session_id=session_id,
            stream=stream,
            send_message=send_message,
            offer_sdp=offer_sdp,
        )
        session_holder.append(session)
        return session

    def _translate_error(self, key: str, default: str, **placeholders: object) -> str:
        """Resolve a localized WebRTC error message for the active HA language."""
        translation_key = f"component.{DOMAIN}.exceptions.{key}.message"
        template: str | None = None
        if self.hass is not None:
            language = getattr(getattr(self.hass, "config", None), "language", None) or "en"
            cached = async_get_cached_translations(
                self.hass, language, "exceptions", DOMAIN
            )
            template = cached.get(translation_key)
        if not template:
            template = self._exception_translations.get(translation_key)
        message_template = template or default
        if not placeholders:
            return message_template
        try:
            return message_template.format(**placeholders)
        except (KeyError, ValueError):
            return default.format(**placeholders)

    def _emit_offer_error(self, session: _WebRTCSession, err: Exception) -> None:
        """Translate a Ring/network exception into a WebRTCError for the frontend."""
        if session.error_sent or session.closed_by_client:
            return
        session.error_sent = True

        unwrapped = _unwrap_ring_exception(err)
        if isinstance(unwrapped, AuthenticationError):
            _LOGGER.warning(
                "Authentication error starting WebRTC session %s for %s: %s",
                session.session_id,
                self._device.name,
                unwrapped,
            )
            self._ring_entry.async_start_reauth(self.hass)
            session.send_message(
                WebRTCError(
                    "authentication_failed",
                    self._translate_error(
                        "authentication_failed",
                        "Ring authentication failed. Please re-authenticate the Ring integration.",
                    ),
                )
            )
        elif isinstance(unwrapped, (RingTimeout, TimeoutError)):
            _LOGGER.warning(
                "Timeout starting WebRTC session %s for %s: %s",
                session.session_id,
                self._device.name,
                unwrapped,
            )
            session.send_message(
                WebRTCError(
                    "ring_timeout",
                    self._translate_error(
                        "ring_timeout",
                        "Timed out waiting for Ring WebRTC signaling.",
                    ),
                )
            )
        elif isinstance(unwrapped, RingError):
            _LOGGER.warning(
                "Ring error starting WebRTC session %s for %s: %s",
                session.session_id,
                self._device.name,
                unwrapped,
            )
            session.send_message(
                WebRTCError(
                    "ring_error",
                    self._translate_error(
                        "ring_error",
                        "Ring WebRTC error: {error}",
                        error=unwrapped,
                    ),
                )
            )
        elif isinstance(unwrapped, OSError):
            _LOGGER.warning(
                "Network error starting WebRTC session %s for %s: %s",
                session.session_id,
                self._device.name,
                unwrapped,
            )
            session.send_message(
                WebRTCError(
                    "connection_error",
                    self._translate_error(
                        "connection_error",
                        "Network error connecting to Ring WebRTC: {error}",
                        error=unwrapped,
                    ),
                )
            )
        else:
            _LOGGER.exception(
                "Unexpected error starting WebRTC session %s for %s",
                session.session_id,
                self._device.name,
            )
            session.send_message(
                WebRTCError(
                    "webrtc_offer_failed",
                    self._translate_error(
                        "webrtc_offer_failed",
                        "Unexpected error starting Ring WebRTC stream: {error}",
                        error=err,
                    ),
                )
            )

    @override
    async def async_on_webrtc_candidate(
        self, session_id: str, candidate: RTCIceCandidateInit
    ) -> None:
        """Forward a browser ICE candidate to the active Ring WebRTC session."""
        if not candidate.candidate:
            _LOGGER.debug(
                "Ignoring empty end-of-candidates ICE notification for session %s",
                session_id,
            )
            return

        if candidate.sdp_m_line_index is None:
            _LOGGER.debug(
                "Ignoring ICE candidate without sdp_m_line_index for session %s",
                session_id,
            )
            return

        session = self._sessions.get(session_id)
        if session is None or session.closed_by_client:
            _LOGGER.debug(
                "Ignoring ICE candidate for unknown or closed session %s",
                session_id,
            )
            return

        _LOGGER.debug(
            "Forwarding browser ICE candidate for %s (%s, mline=%s): %s",
            self._device.name,
            session_id,
            candidate.sdp_m_line_index,
            candidate.candidate,
        )
        try:
            await session.stream.on_ice_candidate(
                candidate.candidate, candidate.sdp_m_line_index
            )
        except (RingError, TimeoutError, OSError) as err:
            _LOGGER.debug(
                "Failed sending ICE candidate for %s (%s): %s",
                self._device.name,
                session_id,
                err,
            )

    @callback
    @override
    def close_webrtc_session(self, session_id: str) -> None:
        """Synchronously handle Home Assistant closing a WebRTC session."""
        super().close_webrtc_session(session_id)
        session = self._sessions.pop(session_id, None)
        if session is None:
            return

        session.closed_by_client = True
        self._cancel_answer_timeout(session)
        self._set_streaming_state()

        _LOGGER.debug(
            "Closing WebRTC session %s for %s (client_close)",
            session_id,
            self._device.name,
        )
        self._schedule_teardown(session.stream, session_id, reason="client_close")

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Close all open WebRTC sessions when the entity is removed or unloaded."""
        for session_id in list(self._sessions):
            await self._async_close_session(session_id, reason="entity_removed")

        if self._closing_tasks:
            await asyncio.gather(*list(self._closing_tasks), return_exceptions=True)

        await super().async_will_remove_from_hass()

    async def _async_answer_timeout(self, session_id: str) -> None:
        """Fail cleanly if Ring never delivers an SDP answer within timeout."""
        try:
            await asyncio.sleep(WEBRTC_ANSWER_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            return

        session = self._sessions.get(session_id)
        if (
            session is None
            or session.answer_received
            or session.closed_by_client
            or session.closed_by_server
        ):
            return

        _LOGGER.warning(
            "Timed out after %.1fs waiting for Ring SDP answer (%s, session=%s)",
            WEBRTC_ANSWER_TIMEOUT_SECONDS,
            self._device.name,
            session_id,
        )
        self._pop_matching_session(session_id, session)
        session.closed_by_client = True
        self._set_streaming_state()

        if not session.error_sent:
            session.error_sent = True
            session.send_message(
                WebRTCError(
                    "webrtc_answer_timeout",
                    self._translate_error(
                        "webrtc_answer_timeout",
                        "Timed out waiting for SDP answer from Ring.",
                    ),
                )
            )

        await self._async_teardown_stream(
            session.stream, session_id, reason="answer_timeout"
        )

    async def _async_close_session(self, session_id: str, *, reason: str) -> None:
        """Close and clean up an active session synchronously from async context."""
        session = self._sessions.pop(session_id, None)
        if session is None:
            return

        session.closed_by_client = True
        self._cancel_answer_timeout(session)
        self._set_streaming_state()
        await self._async_teardown_stream(session.stream, session_id, reason=reason)

    def _schedule_teardown(
        self, stream: RingWebRtcStream, session_id: str, *, reason: str
    ) -> None:
        """Schedule asynchronous stream teardown from a synchronous callback."""
        coro = self._async_teardown_stream(stream, session_id, reason=reason)
        if self.hass is not None:
            task = self.hass.async_create_task(
                coro,
                f"ring_doorbell_2way close {self._device_api_id} {session_id}",
            )
        else:
            task = asyncio.create_task(coro)
        self._closing_tasks.add(task)
        task.add_done_callback(self._closing_tasks.discard)

    async def _async_teardown_stream(
        self, stream: RingWebRtcStream, session_id: str, *, reason: str
    ) -> None:
        """Send a graceful Ring close message and close the underlying WebRTC stream."""
        websocket = getattr(stream, "websocket", None)
        ring_session_id = getattr(stream, "session_id", None)
        if websocket is not None and ring_session_id:
            with contextlib.suppress(Exception):
                close_msg = stream.get_session_message(
                    "close", {"reason": {"code": 0, "text": ""}}
                )
                async with asyncio.timeout(WEBRTC_GRACEFUL_CLOSE_SEND_TIMEOUT):
                    await websocket.send(json.dumps(close_msg))

        try:
            async with asyncio.timeout(WEBRTC_CLOSE_TIMEOUT_SECONDS):
                await stream.close()
        except TimeoutError:
            _LOGGER.debug(
                "Timed out closing Ring WebRTC stream %s (%s); cancelling background tasks",
                session_id,
                reason,
            )
            self._cancel_stream_tasks(stream)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug(
                "Error closing Ring WebRTC stream %s (%s): %s",
                session_id,
                reason,
                err,
            )
            self._cancel_stream_tasks(stream)
        else:
            _LOGGER.debug(
                "Closed Ring WebRTC stream %s for %s (%s)",
                session_id,
                self._device.name,
                reason,
            )

    @staticmethod
    def _cancel_stream_tasks(stream: RingWebRtcStream) -> None:
        """Cancel dangling reader/ping tasks if stream.close() aborted early."""
        current = asyncio.current_task()
        for task_attr in ("ping_task", "read_task"):
            task = getattr(stream, task_attr, None)
            if isinstance(task, asyncio.Task) and task is not current and not task.done():
                task.cancel()
            setattr(stream, task_attr, None)

    @staticmethod
    def _cancel_answer_timeout(session: _WebRTCSession) -> None:
        """Cancel the pending answer timeout task unless running inside it."""
        task = session.answer_timeout_task
        session.answer_timeout_task = None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()

    def _pop_matching_session(
        self, session_id: str, session: _WebRTCSession
    ) -> None:
        """Remove ``session_id`` only if it still points to ``session``."""
        if self._sessions.get(session_id) is session:
            self._sessions.pop(session_id, None)

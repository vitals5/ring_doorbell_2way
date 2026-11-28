"""Unit tests for RingDoorbellTwoWayCamera WebRTC and snapshot behavior."""

from __future__ import annotations

import asyncio
import json
import unittest
from typing import ClassVar
from unittest.mock import patch

from tests.ha_stubs import install_stubs

install_stubs()

from homeassistant.components.camera import (
    CameraEntityCapabilities,
    CameraEntityFeature,
    WebRTCAnswer,
    WebRTCCandidate,
    WebRTCError,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from ring_doorbell import (
    AuthenticationError,
    RingDevices,
    RingDoorBell,
    RingError,
    RingTimeout,
)
from ring_doorbell.webrtcstream import RingWebRtcMessage
from webrtc_models import RTCIceCandidateInit

from custom_components.ring_doorbell_2way import RingTwoWayRuntimeData
from custom_components.ring_doorbell_2way.camera import (
    RingDoorbellTwoWayCamera,
    async_setup_entry,
)

OFFER_SDP = (
    "v=0\r\n"
    "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\n"
    "a=mid:0\r\n"
    "a=sendrecv\r\n"
    "a=rtpmap:111 opus/48000/2\r\n"
    "m=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
    "a=mid:1\r\n"
    "a=recvonly\r\n"
    "a=rtpmap:96 H264/90000\r\n"
)

RAW_ANSWER_SDP = (
    "v=0\r\n"
    "m=audio 5000 UDP/TLS/RTP/SAVPF 111\r\n"
    "a=mid:0\r\n"
    "a=sendrecv\r\n"
    "a=rtpmap:111 opus/48000/2\r\n"
    "m=video 5002 UDP/TLS/RTP/SAVPF 96\r\n"
    "a=mid:1\r\n"
    "a=sendrecv\r\n"
    "a=rtpmap:96 H264/90000\r\n"
)


class _FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, payload: str) -> None:
        self.sent.append(payload)


class _FakeRingWebRtcStream:
    instances: ClassVar[list[_FakeRingWebRtcStream]] = []
    generate_error: Exception | None = None
    auto_answer: bool = True

    def __init__(
        self,
        ring: object,
        device_api_id: int,
        *,
        keep_alive_timeout: int | None = None,
        on_message_callback: object = None,
        on_close_callback: object = None,
    ) -> None:
        self.device_api_id = device_api_id
        self.keep_alive_timeout = keep_alive_timeout
        self.on_message_callback = on_message_callback
        self.on_close_callback = on_close_callback
        self.websocket = _FakeWebSocket()
        self.session_id = "ring-session-abc"
        self.read_task: asyncio.Task[None] | None = None
        self.ping_task: asyncio.Task[None] | None = None
        self.ice_candidates_sent: list[tuple[str, int]] = []
        self.closed = False
        _FakeRingWebRtcStream.instances.append(self)

    def get_session_message(self, method: str, body: dict[str, object]) -> dict[str, object]:
        return {
            "method": method,
            "dialog_id": "dlg-1",
            "body": {**body, "doorbot_id": self.device_api_id, "session_id": self.session_id},
        }

    async def generate(self, sdp_offer: str) -> None:
        if self.generate_error is not None:
            raise self.generate_error
        if self.auto_answer and self.on_message_callback is not None:
            self.on_message_callback(RingWebRtcMessage(answer=RAW_ANSWER_SDP))
            self.on_message_callback(
                RingWebRtcMessage(
                    candidate="candidate:1 1 UDP 2130706431 1.2.3.4 5000 typ host",
                    sdp_m_line_index=0,
                )
            )

    async def on_ice_candidate(self, candidate: str, m_line_index: int) -> None:
        self.ice_candidates_sent.append((candidate, m_line_index))

    async def close(self) -> None:
        self.closed = True


class TestCameraEntity(unittest.IsolatedAsyncioTestCase):
    """Test cases for RingDoorbellTwoWayCamera."""

    def setUp(self) -> None:
        _FakeRingWebRtcStream.instances.clear()
        _FakeRingWebRtcStream.generate_error = None
        _FakeRingWebRtcStream.auto_answer = True

        self.hass = HomeAssistant()
        self.doorbell = RingDoorBell(
            device_api_id=42,
            device_id="11:22:33:44:55:66",
            name="Haustür",
            kind="doorbell_pro_2",
            model="Doorbell Pro 2",
        )
        self.stickup_cam = RingDoorBell(
            device_api_id=99,
            device_id="66:55:44:33:22:11",
            name="Garten",
            kind="stickup_cam_v4",
            model="Stick Up Cam",
        )
        self.devices = RingDevices([self.doorbell], [self.stickup_cam])
        self.coordinator = DataUpdateCoordinator(self.devices)
        self.ring_entry = ConfigEntry(domain="ring", entry_id="ring_1", title="Ring")
        self.runtime_data = RingTwoWayRuntimeData(
            ring_entry_id="ring_1",
            ring_entry=self.ring_entry,
            ring_api=object(),  # type: ignore[arg-type]
            devices_coordinator=self.coordinator,
            include_cameras=False,
        )

    def _make_camera(self) -> RingDoorbellTwoWayCamera:
        cam = RingDoorbellTwoWayCamera(self.doorbell, self.runtime_data)
        cam.hass = self.hass
        cam.entity_id = "camera.haustur_two_way_audio"
        return cam

    async def test_setup_filters_doorbells_vs_cameras(self) -> None:
        """Setup creates entities only for doorbells unless include_cameras is True."""
        added: list[RingDoorbellTwoWayCamera] = []
        entry = ConfigEntry(entry_id="e1", runtime_data=self.runtime_data)
        await async_setup_entry(self.hass, entry, added.extend)
        self.assertEqual([cam._device_api_id for cam in added], [42])

        self.runtime_data.include_cameras = True
        added_all: list[RingDoorbellTwoWayCamera] = []
        await async_setup_entry(self.hass, entry, added_all.extend)
        self.assertEqual([cam._device_api_id for cam in added_all], [42, 99])

    async def test_capabilities_offer_candidate_and_close_lifecycle(self) -> None:
        """Camera declares STREAM + two_way_audio, normalizes answer, and closes cleanly."""
        cam = self._make_camera()
        self.assertEqual(cam._attr_translation_key, "live_2_way")
        self.assertEqual(cam.supported_features, CameraEntityFeature.STREAM)
        self.assertEqual(
            cam.camera_entity_capabilities,
            CameraEntityCapabilities(two_way_audio=True),
        )
        self.assertTrue(cam._supports_native_async_webrtc)

        messages: list[object] = []
        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(OFFER_SDP, "sess-1", messages.append)

            self.assertTrue(cam.is_streaming)
            self.assertEqual(len(messages), 2)
            self.assertIsInstance(messages[0], WebRTCAnswer)
            answer_msg = messages[0]
            assert isinstance(answer_msg, WebRTCAnswer)
            self.assertIn("a=sendonly", answer_msg.answer)
            self.assertIsInstance(messages[1], WebRTCCandidate)

            await cam.async_on_webrtc_candidate(
                "sess-1",
                RTCIceCandidateInit("candidate:2 1 UDP 1 5.6.7.8 6000 typ srflx", sdp_m_line_index=0),
            )
            stream = _FakeRingWebRtcStream.instances[0]
            self.assertEqual(len(stream.ice_candidates_sent), 1)

            cam.close_webrtc_session("sess-1")
            await asyncio.sleep(0)
            self.assertFalse(cam.is_streaming)
            self.assertTrue(stream.closed)
            self.assertTrue(stream.websocket.sent)
            sent_payload = json.loads(stream.websocket.sent[-1])
            self.assertEqual(sent_payload["method"], "close")

    async def test_new_offer_replaces_existing_session(self) -> None:
        """Starting a second WebRTC session closes the previous session first."""
        cam = self._make_camera()
        messages_1: list[object] = []
        messages_2: list[object] = []

        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(OFFER_SDP, "sess-1", messages_1.append)
            await cam.async_handle_async_webrtc_offer(OFFER_SDP, "sess-2", messages_2.append)

            first_stream, second_stream = _FakeRingWebRtcStream.instances
            self.assertTrue(first_stream.closed)
            self.assertFalse(second_stream.closed)
            self.assertEqual(list(cam._sessions), ["sess-2"])

            await cam.async_will_remove_from_hass()
            self.assertTrue(second_stream.closed)
            self.assertEqual(cam._sessions, {})

    async def test_server_initiated_close_detaches_read_task_and_emits_error(self) -> None:
        """Server-side close inside reader task must not self-await and forwards error."""
        cam = self._make_camera()
        messages: list[object] = []
        _FakeRingWebRtcStream.auto_answer = False

        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(OFFER_SDP, "sess-srv", messages.append)
            stream = _FakeRingWebRtcStream.instances[0]

            async def _simulate_server_close() -> None:
                stream.read_task = asyncio.current_task()
                assert stream.on_close_callback is not None
                await stream.on_close_callback()
                assert stream.on_message_callback is not None
                stream.on_message_callback(
                    RingWebRtcMessage(error_code="normal_close", error_message="Stream ended")
                )

            task = asyncio.create_task(_simulate_server_close())
            await task

            self.assertIsNone(stream.read_task)
            self.assertFalse(cam.is_streaming)
            self.assertEqual(len(messages), 1)
            self.assertIsInstance(messages[0], WebRTCError)
            err = messages[0]
            assert isinstance(err, WebRTCError)
            self.assertEqual(err.code, "normal_close")

    async def test_offer_error_wrapping_triggers_reauth_and_timeout_handling(self) -> None:
        """Wrapped AuthenticationError triggers reauth; RingTimeout emits ring_timeout."""
        cam = self._make_camera()
        messages_auth: list[object] = []

        wrapped_auth = RingError("Error generating RTC stream")
        wrapped_auth.__cause__ = AuthenticationError("token expired")
        _FakeRingWebRtcStream.generate_error = wrapped_auth

        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(
                OFFER_SDP, "sess-auth", messages_auth.append
            )

        self.assertTrue(self.ring_entry.reauth_started)
        self.assertEqual(len(messages_auth), 1)
        self.assertIsInstance(messages_auth[0], WebRTCError)
        assert isinstance(messages_auth[0], WebRTCError)
        self.assertEqual(messages_auth[0].code, "authentication_failed")
        self.assertFalse(cam.is_streaming)
        self.assertTrue(_FakeRingWebRtcStream.instances[0].closed)

        messages_timeout: list[object] = []
        _FakeRingWebRtcStream.generate_error = RingTimeout("timeout")
        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(
                OFFER_SDP, "sess-to", messages_timeout.append
            )

        self.assertEqual(len(messages_timeout), 1)
        self.assertIsInstance(messages_timeout[0], WebRTCError)
        assert isinstance(messages_timeout[0], WebRTCError)
        self.assertEqual(messages_timeout[0].code, "ring_timeout")
        self.assertTrue(_FakeRingWebRtcStream.instances[1].closed)

    async def test_answer_timeout_watchdog_closes_stale_session(self) -> None:
        """If Ring never responds with an SDP answer, the watchdog emits WebRTCError."""
        cam = self._make_camera()
        messages: list[object] = []
        _FakeRingWebRtcStream.auto_answer = False

        with (
            patch(
                "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
                _FakeRingWebRtcStream,
            ),
            patch(
                "custom_components.ring_doorbell_2way.camera.WEBRTC_ANSWER_TIMEOUT_SECONDS",
                0.02,
            ),
        ):
            await cam.async_handle_async_webrtc_offer(OFFER_SDP, "sess-wd", messages.append)
            await asyncio.sleep(0.06)

        stream = _FakeRingWebRtcStream.instances[0]
        self.assertTrue(stream.closed)
        self.assertFalse(cam.is_streaming)
        self.assertEqual(len(messages), 1)
        self.assertIsInstance(messages[0], WebRTCError)
        assert isinstance(messages[0], WebRTCError)
        self.assertEqual(messages[0].code, "webrtc_answer_timeout")

    async def test_localized_webrtc_error_messages_en_and_de(self) -> None:
        """WebRTC runtime errors resolve in English and German according to HA language."""
        cam = self._make_camera()
        self.hass.config.language = "de"
        de_messages: list[object] = []
        _FakeRingWebRtcStream.generate_error = RingTimeout("timeout")

        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(
                OFFER_SDP, "sess-de", de_messages.append
            )

        assert isinstance(de_messages[0], WebRTCError)
        self.assertEqual(
            de_messages[0].message,
            "Zeitüberschreitung beim Warten auf die Ring-WebRTC-Signalisierung.",
        )

        self.hass.config.language = "en"
        en_messages: list[object] = []
        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(
                OFFER_SDP, "sess-en", en_messages.append
            )

        assert isinstance(en_messages[0], WebRTCError)
        self.assertEqual(
            en_messages[0].message,
            "Timed out waiting for Ring WebRTC signaling.",
        )

    async def test_snapshot_cache_and_skip_during_active_stream(self) -> None:
        """Snapshots are cached and skipped while a WebRTC stream is active."""
        cam = self._make_camera()
        call_count = 0

        async def _fake_snapshot(retries: int = 3, delay: int = 1) -> bytes:
            nonlocal call_count
            call_count += 1
            return b"jpeg-bytes-1"

        self.doorbell.async_get_snapshot = _fake_snapshot  # type: ignore[method-assign]

        first = await cam.async_camera_image()
        second = await cam.async_camera_image()
        self.assertEqual(first, b"jpeg-bytes-1")
        self.assertEqual(second, b"jpeg-bytes-1")
        self.assertEqual(call_count, 1)

        # Force TTL expiry and verify active stream returns cached image without calling API.
        cam._last_snapshot_time = 0.0
        _FakeRingWebRtcStream.auto_answer = False
        with patch(
            "custom_components.ring_doorbell_2way.camera.RingWebRtcStream",
            _FakeRingWebRtcStream,
        ):
            await cam.async_handle_async_webrtc_offer(OFFER_SDP, "sess-snap", lambda _: None)
            during_stream = await cam.async_camera_image()
            self.assertEqual(during_stream, b"jpeg-bytes-1")
            self.assertEqual(call_count, 1)
            await cam.async_will_remove_from_hass()


if __name__ == "__main__":
    unittest.main()

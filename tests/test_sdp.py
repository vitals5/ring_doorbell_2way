"""Unit tests for SDP parsing, inspection, and RFC 3264 normalization."""

from __future__ import annotations

import unittest

from custom_components.ring_doorbell_2way.sdp import (
    format_media_summary,
    inspect_offer_audio,
    normalize_answer_sdp,
    parse_sdp_media_summary,
)

SAMPLE_OFFER = (
    "v=0\r\n"
    "o=- 12345 2 IN IP4 127.0.0.1\r\n"
    "s=-\r\n"
    "t=0 0\r\n"
    "m=audio 9 UDP/TLS/RTP/SAVPF 111 0\r\n"
    "a=mid:0\r\n"
    "a=sendrecv\r\n"
    "a=rtpmap:111 opus/48000/2\r\n"
    "a=rtpmap:0 PCMU/8000\r\n"
    "m=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
    "a=mid:1\r\n"
    "a=recvonly\r\n"
    "a=rtpmap:96 H264/90000\r\n"
)


class TestSDPHelpers(unittest.TestCase):
    """Test cases for SDP helper functions."""

    def test_parse_and_format_media_summary(self) -> None:
        """Media sections, mids, directions, and codecs should parse accurately."""
        sections = parse_sdp_media_summary(SAMPLE_OFFER)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0].kind, "audio")
        self.assertEqual(sections[0].mid, "0")
        self.assertEqual(sections[0].direction, "sendrecv")
        self.assertEqual(sections[0].codecs, ("opus/48000/2", "PCMU/8000"))
        self.assertEqual(sections[1].kind, "video")
        self.assertEqual(sections[1].direction, "recvonly")

        summary = format_media_summary(sections)
        self.assertIn("audio(mid=0, dir=sendrecv, codecs=opus/48000/2,PCMU/8000)", summary)
        self.assertIn("video(mid=1, dir=recvonly, codecs=H264/90000)", summary)

    def test_inspect_offer_audio_ready(self) -> None:
        """Valid sendrecv audio offer with opus/PCMU produces no diagnostic issues."""
        self.assertEqual(inspect_offer_audio(SAMPLE_OFFER), [])

    def test_inspect_offer_audio_flags_recvonly_and_missing_codec(self) -> None:
        """Non-sendrecv direction and non-Ring codecs are flagged clearly."""
        bad_offer = (
            "v=0\r\n"
            "m=audio 9 UDP/TLS/RTP/SAVPF 97\r\n"
            "a=mid:0\r\n"
            "a=recvonly\r\n"
            "a=rtpmap:97 L16/16000\r\n"
        )
        notes = inspect_offer_audio(bad_offer)
        self.assertEqual(len(notes), 2)
        self.assertIn("direction=recvonly", notes[0])
        self.assertIn("opus/PCMU/PCMA", notes[1])

    def test_normalize_answer_fixes_multi_section_video_direction(self) -> None:
        """When m=audio sendrecv precedes m=video recvonly, Ring's video sendrecv becomes sendonly."""
        ring_answer = (
            "v=0\r\n"
            "o=- 999 1 IN IP4 34.1.2.3\r\n"
            "s=-\r\n"
            "t=0 0\r\n"
            "m=audio 5000 UDP/TLS/RTP/SAVPF 111\r\n"
            "a=mid:0\r\n"
            "a=sendrecv\r\n"
            "a=rtpmap:111 opus/48000/2\r\n"
            "m=video 5002 UDP/TLS/RTP/SAVPF 96\r\n"
            "a=mid:1\r\n"
            "a=sendrecv\r\n"
            "a=rtpmap:96 H264/90000\r\n"
        )
        normalized, adjustments, warnings = normalize_answer_sdp(SAMPLE_OFFER, ring_answer)
        self.assertEqual(warnings, [])
        self.assertEqual(len(adjustments), 1)
        self.assertIn("m=video (mid=1): rewrote a=sendrecv -> a=sendonly", adjustments[0])

        sections = parse_sdp_media_summary(normalized)
        self.assertEqual(sections[0].direction, "sendrecv")
        self.assertEqual(sections[1].direction, "sendonly")
        self.assertTrue(normalized.endswith("\r\n"))

    def test_normalize_answer_preserves_sendrecv_and_warns_on_downgrade(self) -> None:
        """Ring downgrading audio to sendonly emits a warning without forging sendrecv."""
        ring_answer = (
            "v=0\n"
            "m=audio 5000 UDP/TLS/RTP/SAVPF 0\n"
            "a=mid:0\n"
            "a=sendonly\n"
            "a=rtpmap:0 PCMU/8000\n"
            "m=video 5002 UDP/TLS/RTP/SAVPF 96\n"
            "a=mid:1\n"
            "a=sendonly\n"
            "a=rtpmap:96 H264/90000\n"
        )
        normalized, adjustments, warnings = normalize_answer_sdp(SAMPLE_OFFER, ring_answer)
        self.assertEqual(normalized, ring_answer)
        self.assertEqual(adjustments, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("direction=sendonly instead of sendrecv", warnings[0])
        self.assertIn("PCMU/8000", warnings[0])


if __name__ == "__main__":
    unittest.main()

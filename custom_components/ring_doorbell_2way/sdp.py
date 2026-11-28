"""SDP parsing, diagnostics, and RFC 3264 normalization helpers for Ring WebRTC."""

from __future__ import annotations

from dataclasses import dataclass

VALID_DIRECTIONS = frozenset({"sendrecv", "sendonly", "recvonly", "inactive"})
RING_COMPATIBLE_AUDIO_CODECS = frozenset({"opus", "pcmu", "pcma"})


@dataclass(frozen=True, slots=True)
class MediaSectionInfo:
    """Summary metadata extracted from a single SDP ``m=`` media section."""

    index: int
    kind: str
    mid: str | None
    direction: str | None
    codecs: tuple[str, ...]


def _split_sdp_sections(sdp: str) -> tuple[list[str], list[list[str]]]:
    """Split an SDP document into session-level lines and per-media blocks."""
    session_lines: list[str] = []
    media_blocks: list[list[str]] = []
    current_block: list[str] | None = None

    for line in sdp.splitlines():
        if line.startswith("m="):
            current_block = [line]
            media_blocks.append(current_block)
        elif current_block is not None:
            current_block.append(line)
        else:
            session_lines.append(line)

    return session_lines, media_blocks


def _extract_direction(lines: list[str]) -> str | None:
    """Extract the SDP direction attribute from a list of SDP lines."""
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("a="):
            attr = stripped[2:]
            if attr in VALID_DIRECTIONS:
                return attr
    return None


def _extract_media_kind(m_line: str) -> str:
    """Return the lowercase media kind from an ``m=`` line."""
    return m_line[2:].split(" ", 1)[0].strip().lower()


def _extract_mid(lines: list[str]) -> str | None:
    """Return the ``a=mid:`` value if present in a media section."""
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("a=mid:"):
            return stripped[6:].strip()
    return None


def _extract_codecs(lines: list[str]) -> tuple[str, ...]:
    """Extract unique ``a=rtpmap:`` codec descriptions in declaration order."""
    codecs: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("a=rtpmap:"):
            continue
        payload_and_codec = stripped[9:].split(None, 1)
        if len(payload_and_codec) != 2:
            continue
        codec = payload_and_codec[1].strip()
        if codec and codec not in seen:
            seen.add(codec)
            codecs.append(codec)
    return tuple(codecs)


def _rewrite_block_direction(block: list[str], old_dir: str, new_dir: str) -> list[str]:
    """Replace ``a=<old_dir>`` with ``a=<new_dir>`` within a single media block."""
    target = f"a={old_dir}"
    replacement = f"a={new_dir}"
    return [replacement if line.strip() == target else line for line in block]


def parse_sdp_media_summary(sdp: str) -> list[MediaSectionInfo]:
    """Parse all ``m=`` media sections from an SDP payload."""
    session_lines, media_blocks = _split_sdp_sections(sdp)
    session_direction = _extract_direction(session_lines)
    sections: list[MediaSectionInfo] = []

    for index, block in enumerate(media_blocks):
        kind = _extract_media_kind(block[0])
        mid = _extract_mid(block)
        direction = _extract_direction(block) or session_direction
        codecs = _extract_codecs(block)
        sections.append(
            MediaSectionInfo(
                index=index,
                kind=kind,
                mid=mid,
                direction=direction,
                codecs=codecs,
            )
        )

    return sections


def format_media_summary(sections: list[MediaSectionInfo]) -> str:
    """Format parsed SDP media sections into a concise single-line string."""
    if not sections:
        return "<no media sections>"

    parts: list[str] = []
    for section in sections:
        mid_label = section.mid if section.mid is not None else str(section.index)
        dir_label = section.direction or "unset"
        codecs_label = ",".join(section.codecs) if section.codecs else "none"
        parts.append(
            f"{section.kind}(mid={mid_label}, dir={dir_label}, codecs={codecs_label})"
        )
    return "; ".join(parts)


def inspect_offer_audio(offer_sdp: str) -> list[str]:
    """Inspect ``m=audio`` sections in a browser offer for two-way audio readiness.

    Returns diagnostic messages describing missing audio sections, non-``sendrecv``
    directions, or missing Ring-compatible audio codecs.
    """
    sections = parse_sdp_media_summary(offer_sdp)
    audio_sections = [section for section in sections if section.kind == "audio"]
    if not audio_sections:
        return [
            "Offer SDP contains no m=audio section; two-way audio cannot be negotiated."
        ]

    notes: list[str] = []
    for section in audio_sections:
        label = f"mid={section.mid}" if section.mid is not None else f"index={section.index}"
        if section.direction != "sendrecv":
            notes.append(
                f"Offer m=audio ({label}) has direction={section.direction or 'unset'} "
                "instead of a=sendrecv."
            )

        codec_names = {codec.split("/", 1)[0].lower() for codec in section.codecs}
        if not codec_names.intersection(RING_COMPATIBLE_AUDIO_CODECS):
            offered = ", ".join(section.codecs) or "none"
            notes.append(
                f"Offer m=audio ({label}) does not list opus/PCMU/PCMA "
                f"(offered: {offered})."
            )

    return notes


def normalize_answer_sdp(
    offer_sdp: str, answer_sdp: str
) -> tuple[str, list[str], list[str]]:
    """Normalize a Ring SDP answer against the browser's offer per RFC 3264.

    ``python-ring-doorbell``'s ``force_correct_sdp_answer`` reuses a single regex
    iterator over the answer across outer loop iterations, so when ``m=audio``
    precedes ``m=video`` in the offer, ``m=video`` (offered ``recvonly``) can keep
    an invalid ``a=sendrecv`` in the answer and cause browsers to reject it.

    Returns ``(normalized_answer_sdp, adjustments, warnings)``:
    - ``adjustments`` lists RFC 3264 direction fixes applied to the answer.
    - ``warnings`` reports non-``sendrecv`` audio answers without forging ``sendrecv``.
    """
    offer_session, offer_blocks = _split_sdp_sections(offer_sdp)
    answer_session, answer_blocks = _split_sdp_sections(answer_sdp)
    offer_session_dir = _extract_direction(offer_session)
    answer_session_dir = _extract_direction(answer_session)

    adjustments: list[str] = []
    warnings: list[str] = []

    if len(offer_blocks) != len(answer_blocks):
        warnings.append(
            f"Media section count mismatch between offer ({len(offer_blocks)}) "
            f"and answer ({len(answer_blocks)})."
        )

    normalized_blocks: list[list[str]] = []
    for index, answer_block in enumerate(answer_blocks):
        if index >= len(offer_blocks):
            normalized_blocks.append(answer_block)
            continue

        offer_block = offer_blocks[index]
        offer_kind = _extract_media_kind(offer_block[0])
        answer_kind = _extract_media_kind(answer_block[0])
        mid = _extract_mid(answer_block) or _extract_mid(offer_block)
        label = f"mid={mid}" if mid is not None else f"index={index}"

        if offer_kind != answer_kind:
            warnings.append(
                f"Media section kind mismatch at index={index}: "
                f"offer={offer_kind}, answer={answer_kind}."
            )
            normalized_blocks.append(answer_block)
            continue

        offer_dir = _extract_direction(offer_block) or offer_session_dir
        answer_dir = _extract_direction(answer_block) or answer_session_dir
        block_has_explicit_dir = _extract_direction(answer_block) is not None

        updated_block = answer_block
        if offer_dir == "recvonly" and answer_dir == "sendrecv" and block_has_explicit_dir:
            updated_block = _rewrite_block_direction(answer_block, "sendrecv", "sendonly")
            adjustments.append(
                f"m={answer_kind} ({label}): rewrote a=sendrecv -> a=sendonly for recvonly offer"
            )
        elif offer_dir == "sendonly" and answer_dir == "sendrecv" and block_has_explicit_dir:
            updated_block = _rewrite_block_direction(answer_block, "sendrecv", "recvonly")
            adjustments.append(
                f"m={answer_kind} ({label}): rewrote a=sendrecv -> a=recvonly for sendonly offer"
            )
        elif (
            offer_dir == "inactive"
            and answer_dir in {"sendrecv", "sendonly", "recvonly"}
            and block_has_explicit_dir
        ):
            updated_block = _rewrite_block_direction(answer_block, answer_dir, "inactive")
            adjustments.append(
                f"m={answer_kind} ({label}): rewrote a={answer_dir} -> a=inactive for inactive offer"
            )
        elif answer_kind == "audio" and offer_dir == "sendrecv" and answer_dir != "sendrecv":
            offer_codecs = ", ".join(_extract_codecs(offer_block)) or "none"
            answer_codecs = ", ".join(_extract_codecs(answer_block)) or "none"
            warnings.append(
                f"Ring answered m=audio ({label}) with direction={answer_dir or 'unset'} "
                f"instead of sendrecv (offer codecs: [{offer_codecs}]; "
                f"answer codecs: [{answer_codecs}]). Two-way uplink audio may be disabled by Ring."
            )

        normalized_blocks.append(updated_block)

    if not adjustments:
        return answer_sdp, adjustments, warnings

    newline = "\r\n" if "\r\n" in answer_sdp else "\n"
    trailing = newline if answer_sdp.endswith(("\r\n", "\n")) else ""
    output_lines = list(answer_session)
    for block in normalized_blocks:
        output_lines.extend(block)
    return newline.join(output_lines) + trailing, adjustments, warnings

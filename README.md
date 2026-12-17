<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/dark_logo.png">
    <source media="(prefers-color-scheme: light)" srcset="brand/logo.png">
    <img src="brand/logo.png" alt="Ring Doorbell Two-Way Audio" width="480">
  </picture>
</p>

# Ring Doorbell Two-Way Audio (`ring_doorbell_2way`)

[![Home Assistant Marketplace](https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vitals5&repository=ring_doorbell_2way&category=integration)
[![GitHub Release](https://img.shields.io/github/v/release/vitals5/ring_doorbell_2way)](https://github.com/vitals5/ring_doorbell_2way/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Validate Integration](https://github.com/vitals5/ring_doorbell_2way/actions/workflows/validate.yml/badge.svg)](https://github.com/vitals5/ring_doorbell_2way/actions/workflows/validate.yml)

A Home Assistant custom integration for **Home Assistant Core 2026.11+** that provides live video and **native bidirectional Two-Way Audio** for Ring Doorbells (and optionally compatible Ring cameras) using Home Assistant's built-in WebRTC camera interface — **no custom Lovelace card required** and **no separate Ring login or 2FA prompt**.

---

## How It Works

* **Reuses Your Existing Ring Session:** Hooks directly into `runtime_data` (`RingData`) of Home Assistant's official `ring` integration. No duplicate credentials or tokens are stored.
* **Multilingual UI (English & German):** Entity names (`Live 2-Way` / `Live 2-Wege`), config & options flows, state attributes, and runtime WebRTC error messages automatically adapt to your Home Assistant language.
* **Native HA 2026.11 Two-Way Audio Support:** Each discovered Ring Doorbell gets a dedicated `Camera` entity declaring `CameraEntityFeature.STREAM` and `CameraEntityCapabilities(two_way_audio=True)`. When viewed over HTTPS with Home Assistant Labs Two-Way Audio enabled, the built-in Home Assistant live player automatically displays the native microphone button.
* **Direct WebRTC Signaling & RFC 3264 SDP Normalization:** Manages `RingWebRtcStream` sessions cleanly per `session_id`, closes stale/hanging sessions on the same device before opening a new one, guards against `python-ring-doorbell`'s server-close self-await deadlock, and normalizes multi-section SDP answers (`m=audio` + `m=video`) per RFC 3264.
* **Conflict-Free Snapshots:** While a WebRTC live stream is active, `async_camera_image` serves the cached still image instead of opening a competing Ring session.

---

## Prerequisites

1. **Home Assistant Core 2026.11 or newer** (required for `CameraEntityCapabilities(two_way_audio=True)` and native frontend talkback controls).
2. **Official `ring` integration configured and loaded** (*Settings → Devices & Services → Ring*).
3. **Enable Home Assistant Labs "Two-way audio":**
   * Go to **Settings → System → Labs** and enable **Two-way audio** (`camera.two_way_audio`).
4. **HTTPS in your browser / Companion App:**
   * Modern browsers block microphone capture (`navigator.mediaDevices.getUserMedia`) over unencrypted `http://` connections (except `localhost`). Access Home Assistant over **HTTPS** (e.g., Nabu Casa or a TLS reverse proxy).

---

## Installation

### Via Home Assistant Marketplace (Recommended)

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vitals5&repository=ring_doorbell_2way&category=integration)

1. Click the **My Home Assistant** badge above, or open **Settings → Marketplace** in Home Assistant and select **Add from link** (custom repository).
2. Enter the repository URL:
   ```text
   https://github.com/vitals5/ring_doorbell_2way
   ```
3. Select category **Integration** (if prompted), click **Install**, and **restart Home Assistant**.

### Manual Installation

1. Download the latest archive from the [Releases](https://github.com/vitals5/ring_doorbell_2way/releases) page.
2. Copy `custom_components/ring_doorbell_2way` into your Home Assistant `<config>/custom_components/ring_doorbell_2way` directory.
3. **Restart Home Assistant**.

---

## Configuration & Options

1. Navigate to **Settings → Devices & Services → Add Integration**.
2. Search for **Ring Doorbell Two-Way Audio**.
3. If the official `ring` integration is not set up yet, the flow aborts with a clear message.
4. Confirm the Ring account to link. Optionally enable **Also include Ring cameras (`include_cameras`)** to expose Stick Up, Floodlight, Spotlight, and Indoor cameras alongside Ring Doorbells.
5. You can toggle `include_cameras` anytime later via **Configure** (Options Flow); the integration automatically reloads afterward.

---

## Diagnostics & Troubleshooting

### Enabling Debug Logging

Add the following to your `configuration.yaml` (or call the `logger.set_level` action from Developer Tools):

```yaml
logger:
  default: info
  logs:
    custom_components.ring_doorbell_2way: debug
    ring_doorbell.webrtcstream: debug
```

### Inspecting SDP Negotiation & `a=sendrecv`

When starting a live stream with the microphone active, `custom_components.ring_doorbell_2way` logs both concise media summaries and full SDP payloads:

1. **Check the browser Offer SDP:** Look for:
   * `WebRTC offer received for ...: audio(mid=0, dir=sendrecv, codecs=opus/48000/2,...); video(...)`
   * Verify `m=audio` reports `dir=sendrecv` (`a=sendrecv`) and lists Ring-compatible codecs (`opus`, `PCMU`, or `PCMA`). If `dir=recvonly` appears, the browser did not request an uplink microphone track (microphone muted or permission denied).
2. **Check Ring's Answer SDP:** Look for:
   * `Raw Ring SDP answer for ...: ...` and `Full raw answer SDP`
   * Verify Ring accepted `m=audio` with `a=sendrecv`. If Ring downgrades audio to `a=sendonly` or `a=inactive`, the integration logs a clear warning (`Ring answered m=audio ... with direction=... instead of sendrecv`) including the offered and accepted codecs without forging `sendrecv`.
   * If you see `SDP normalization (...): m=video (...): rewrote a=sendrecv -> a=sendonly for recvonly offer`, the built-in RFC 3264 multi-section fix is actively resolving the upstream `python-ring-doorbell` regex iterator bug.

### Common Issues

* **Microphone button is missing in the Home Assistant player:**
  * Confirm you are accessing Home Assistant over **HTTPS**.
  * Confirm **Two-way audio** is enabled under **Settings → System → Labs**.
  * Make sure you opened the `ring_doorbell_2way` camera entity (*Live 2-Way* / *Live 2-Wege*) rather than the official `ring` `last_recording` entity.
* **Stream fails to start or hangs after a previous view:**
  * Ring doorbells allow only a limited number of concurrent live sessions. This integration automatically closes any existing session on the device before starting a new one. Check debug logs for `Ring closed WebRTC session` or `ring_timeout`.
* **Authentication error (`authentication_failed`):**
  * The integration automatically triggers the official `ring` integration's re-authentication flow. Re-authenticate there and your two-way audio cameras will resume working.

"""Lightweight Home Assistant and ring-doorbell stubs for standalone unit tests."""

from __future__ import annotations

import asyncio
import json
import sys
import types
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntFlag, StrEnum
from pathlib import Path
from typing import Any


def install_stubs() -> None:
    """Install minimal in-memory stubs into ``sys.modules`` if not already loaded."""
    if "homeassistant" in sys.modules:
        return

    # --- probatio ---
    probatio_mod = types.ModuleType("probatio")

    class _Marker:
        def __init__(self, key: Any, default: Any = None) -> None:
            self.schema = key
            self.default = default

        def __hash__(self) -> int:
            return hash((type(self).__name__, self.schema))

        def __eq__(self, other: object) -> bool:
            return (
                isinstance(other, type(self))
                and self.schema == other.schema
                and self.default == other.default
            )

    class Required(_Marker):
        pass

    class Optional(_Marker):
        pass

    class Schema:
        def __init__(self, schema: dict[Any, Any]) -> None:
            self.schema = schema

    probatio_mod.Required = Required  # type: ignore[attr-defined]
    probatio_mod.Optional = Optional  # type: ignore[attr-defined]
    probatio_mod.Schema = Schema  # type: ignore[attr-defined]
    sys.modules["probatio"] = probatio_mod

    # --- webrtc_models ---
    webrtc_models_mod = types.ModuleType("webrtc_models")

    @dataclass
    class RTCIceCandidateInit:
        candidate: str
        sdp_mid: str | None = None
        sdp_m_line_index: int | None = None

        def to_dict(self) -> dict[str, Any]:
            return {
                "candidate": self.candidate,
                "sdpMid": self.sdp_mid,
                "sdpMLineIndex": self.sdp_m_line_index,
            }

    webrtc_models_mod.RTCIceCandidateInit = RTCIceCandidateInit  # type: ignore[attr-defined]
    sys.modules["webrtc_models"] = webrtc_models_mod

    # --- ring_doorbell ---
    ring_mod = types.ModuleType("ring_doorbell")
    ring_webrtc_mod = types.ModuleType("ring_doorbell.webrtcstream")

    class RingError(Exception):
        pass

    class Requires2FAError(RingError):
        pass

    class AuthenticationError(RingError):
        pass

    class RingTimeout(RingError):
        pass

    class Ring:
        pass

    class RingDoorBell:
        def __init__(
            self,
            *,
            device_api_id: int = 1001,
            device_id: str = "aa:bb:cc:dd:ee:ff",
            name: str = "Front Door",
            kind: str = "doorbell_v4",
            model: str = "Doorbell 4",
        ) -> None:
            self.device_api_id = device_api_id
            self.id = device_api_id
            self.device_id = device_id
            self.name = name
            self.kind = kind
            self.model = model

        async def async_get_snapshot(
            self, retries: int = 3, delay: int = 1
        ) -> bytes | None:
            return b"fake-jpeg"

    class RingDevices:
        def __init__(
            self,
            doorbells: list[RingDoorBell] | None = None,
            stickup_cams: list[RingDoorBell] | None = None,
        ) -> None:
            self.doorbells = doorbells or []
            self.stickup_cams = stickup_cams or []
            self.video_devices = [*self.doorbells, *self.stickup_cams]

        def get_video_device(self, device_api_id: int) -> RingDoorBell:
            for dev in self.video_devices:
                if dev.device_api_id == device_api_id:
                    return dev
            raise RingError(f"video capable device with id {device_api_id} not found")

    @dataclass
    class RingWebRtcMessage:
        answer: str | None = None
        candidate: str | None = None
        sdp_m_line_index: int | None = None
        error_code: str | None = None
        error_message: str | None = None
        session_id: str | None = None

    class RingWebRtcStream:
        def __init__(
            self,
            ring: Any,
            device_api_id: int,
            *,
            keep_alive_timeout: int | None = 30,
            on_message_callback: Callable[[RingWebRtcMessage], None] | None = None,
            on_close_callback: Callable[[], Any] | None = None,
        ) -> None:
            self._ring = ring
            self.device_api_id = device_api_id
            self.keep_alive_timeout = keep_alive_timeout
            self._on_message_callback = on_message_callback
            self._on_close_callback = on_close_callback
            self.websocket: Any = None
            self.session_id: str | None = None
            self.read_task: asyncio.Task[None] | None = None
            self.ping_task: asyncio.Task[None] | None = None

        async def generate(self, sdp_offer: str) -> str | None:
            return None

        async def on_ice_candidate(self, candidate: str, m_line_index: int) -> None:
            return None

        def get_session_message(self, method: str, body: dict[str, Any]) -> dict[str, Any]:
            return {
                "method": method,
                "dialog_id": "dialog-1",
                "body": {
                    **body,
                    "doorbot_id": self.device_api_id,
                    "session_id": self.session_id,
                },
            }

        async def close(self) -> None:
            return None

    ring_mod.AuthenticationError = AuthenticationError  # type: ignore[attr-defined]
    ring_mod.Requires2FAError = Requires2FAError  # type: ignore[attr-defined]
    ring_mod.Ring = Ring  # type: ignore[attr-defined]
    ring_mod.RingDevices = RingDevices  # type: ignore[attr-defined]
    ring_mod.RingDoorBell = RingDoorBell  # type: ignore[attr-defined]
    ring_mod.RingError = RingError  # type: ignore[attr-defined]
    ring_mod.RingTimeout = RingTimeout  # type: ignore[attr-defined]
    ring_webrtc_mod.RingWebRtcMessage = RingWebRtcMessage  # type: ignore[attr-defined]
    ring_webrtc_mod.RingWebRtcStream = RingWebRtcStream  # type: ignore[attr-defined]
    sys.modules["ring_doorbell"] = ring_mod
    sys.modules["ring_doorbell.webrtcstream"] = ring_webrtc_mod

    # --- homeassistant ---
    ha_mod = types.ModuleType("homeassistant")
    ha_const = types.ModuleType("homeassistant.const")
    ha_core = types.ModuleType("homeassistant.core")
    ha_exc = types.ModuleType("homeassistant.exceptions")
    ha_ce = types.ModuleType("homeassistant.config_entries")
    ha_helpers = types.ModuleType("homeassistant.helpers")
    ha_dr = types.ModuleType("homeassistant.helpers.device_registry")
    ha_ep = types.ModuleType("homeassistant.helpers.entity_platform")
    ha_sel = types.ModuleType("homeassistant.helpers.selector")
    ha_tr = types.ModuleType("homeassistant.helpers.translation")
    ha_uc = types.ModuleType("homeassistant.helpers.update_coordinator")
    ha_components = types.ModuleType("homeassistant.components")
    ha_camera = types.ModuleType("homeassistant.components.camera")

    class Platform(StrEnum):
        CAMERA = "camera"

    ha_const.Platform = Platform  # type: ignore[attr-defined]

    def callback(func: Any) -> Any:
        return func

    class _ConfigEntriesManager:
        def __init__(self, entries: list[Any] | None = None) -> None:
            self._entries: list[Any] = list(entries or [])
            self.forwarded: list[tuple[Any, Any]] = []
            self.unloaded: list[tuple[Any, Any]] = []
            self.unload_result: bool = True

        def add(self, entry: Any) -> None:
            self._entries.append(entry)

        def async_entries(self, domain: str | None = None) -> list[Any]:
            if domain is None:
                return list(self._entries)
            return [entry for entry in self._entries if entry.domain == domain]

        def async_get_entry(self, entry_id: str) -> Any | None:
            for entry in self._entries:
                if entry.entry_id == entry_id:
                    return entry
            return None

        async def async_forward_entry_setups(
            self, entry: Any, platforms: Any
        ) -> None:
            self.forwarded.append((entry, list(platforms)))

        async def async_unload_platforms_or_raise(
            self, entry: Any, platforms: Any
        ) -> None:
            if not self.unload_result:
                raise ConfigEntryError("unload failed")
            self.unloaded.append((entry, list(platforms)))

    class HomeAssistant:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}
            self.config = types.SimpleNamespace(language="en")
            self.config_entries = _ConfigEntriesManager()
            self.tasks: list[asyncio.Task[Any]] = []

        def async_create_task(self, target: Any, name: str | None = None) -> asyncio.Task[Any]:
            task = asyncio.create_task(target, name=name)
            self.tasks.append(task)
            return task

    ha_core.HomeAssistant = HomeAssistant  # type: ignore[attr-defined]
    ha_core.callback = callback  # type: ignore[attr-defined]

    class HomeAssistantError(Exception):
        def __init__(
            self,
            *args: object,
            translation_domain: str | None = None,
            translation_key: str | None = None,
            translation_placeholders: dict[str, str] | None = None,
        ) -> None:
            super().__init__(*args)
            self.translation_domain = translation_domain
            self.translation_key = translation_key
            self.translation_placeholders = translation_placeholders

    class ConfigEntryError(HomeAssistantError):
        pass

    class ConfigEntryNotReady(HomeAssistantError):
        pass

    ha_exc.HomeAssistantError = HomeAssistantError  # type: ignore[attr-defined]
    ha_exc.ConfigEntryError = ConfigEntryError  # type: ignore[attr-defined]
    ha_exc.ConfigEntryNotReady = ConfigEntryNotReady  # type: ignore[attr-defined]

    class ConfigEntryState(StrEnum):
        LOADED = "loaded"
        NOT_LOADED = "not_loaded"
        SETUP_ERROR = "setup_error"

    @dataclass
    class ConfigEntry[T]:
        domain: str = "ring_doorbell_2way"
        entry_id: str = "entry_1"
        title: str = "Ring"
        data: dict[str, Any] = field(default_factory=dict)
        options: dict[str, Any] = field(default_factory=dict)
        unique_id: str | None = None
        state: ConfigEntryState = ConfigEntryState.LOADED
        runtime_data: T | None = None
        reauth_started: bool = False

        def async_start_reauth(self, hass: HomeAssistant) -> None:
            self.reauth_started = True

    class AbortFlow(Exception):
        def __init__(self, reason: str) -> None:
            super().__init__(reason)
            self.reason = reason

    ConfigFlowResult = dict[str, Any]

    class _BaseFlow:
        def __init__(self) -> None:
            self.hass: HomeAssistant = HomeAssistant()
            self.unique_id: str | None = None

        def async_abort(self, *, reason: str) -> dict[str, Any]:
            return {"type": "abort", "reason": reason}

        def async_show_form(
            self,
            *,
            step_id: str | None = None,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
                "description_placeholders": description_placeholders or {},
            }

        def async_create_entry(
            self,
            *,
            title: str = "",
            data: dict[str, Any],
            options: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            result: dict[str, Any] = {"type": "create_entry", "data": data}
            if title:
                result["title"] = title
            if options is not None:
                result["options"] = options
            return result

    class ConfigFlow(_BaseFlow):
        def __init_subclass__(cls, *, domain: str = "", **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cls.domain = domain

        def _async_current_entries(self) -> list[ConfigEntry[Any]]:
            return self.hass.config_entries.async_entries(getattr(self, "domain", None))

        async def async_set_unique_id(self, unique_id: str | None) -> None:
            self.unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            if self.unique_id is None:
                return
            for entry in self._async_current_entries():
                if entry.unique_id == self.unique_id:
                    raise AbortFlow("already_configured")

    class OptionsFlow(_BaseFlow):
        config_entry: ConfigEntry[Any]

    class OptionsFlowWithReload(OptionsFlow):
        automatic_reload: bool = True

    ha_ce.AbortFlow = AbortFlow  # type: ignore[attr-defined]
    ha_ce.ConfigEntry = ConfigEntry  # type: ignore[attr-defined]
    ha_ce.ConfigEntryState = ConfigEntryState  # type: ignore[attr-defined]
    ha_ce.ConfigFlow = ConfigFlow  # type: ignore[attr-defined]
    ha_ce.ConfigFlowResult = ConfigFlowResult  # type: ignore[attr-defined]
    ha_ce.OptionsFlow = OptionsFlow  # type: ignore[attr-defined]
    ha_ce.OptionsFlowWithReload = OptionsFlowWithReload  # type: ignore[attr-defined]

    ha_dr.CONNECTION_NETWORK_MAC = "mac"  # type: ignore[attr-defined]

    @dataclass
    class DeviceInfo:
        identifiers: set[tuple[str, str]] = field(default_factory=set)
        connections: set[tuple[str, str]] = field(default_factory=set)
        manufacturer: str | None = None
        model: str | None = None
        name: str | None = None

    ha_dr.DeviceInfo = DeviceInfo  # type: ignore[attr-defined]
    ha_ep.AddConfigEntryEntitiesCallback = Callable[[list[Any]], None]  # type: ignore[attr-defined]

    class SelectSelectorMode(StrEnum):
        LIST = "list"
        DROPDOWN = "dropdown"

    @dataclass
    class SelectOptionDict:
        value: str
        label: str

    @dataclass
    class SelectSelectorConfig:
        options: list[Any]
        mode: SelectSelectorMode = SelectSelectorMode.DROPDOWN

    class SelectSelector:
        def __init__(self, config: SelectSelectorConfig) -> None:
            self.config = config

    class BooleanSelector:
        def __init__(self, config: Any = None) -> None:
            self.config = config

    ha_sel.SelectSelectorMode = SelectSelectorMode  # type: ignore[attr-defined]
    ha_sel.SelectOptionDict = SelectOptionDict  # type: ignore[attr-defined]
    ha_sel.SelectSelectorConfig = SelectSelectorConfig  # type: ignore[attr-defined]
    ha_sel.SelectSelector = SelectSelector  # type: ignore[attr-defined]
    ha_sel.BooleanSelector = BooleanSelector  # type: ignore[attr-defined]

    class DataUpdateCoordinator[T]:
        def __init__(self, data: T | None = None) -> None:
            self.data = data
            self.last_update_success = True

    class CoordinatorEntity[T]:
        _attr_has_entity_name: bool = False
        _attr_translation_key: str | None = None
        _attr_unique_id: str | None = None
        _attr_device_info: DeviceInfo | None = None

        def __init__(
            self, coordinator: DataUpdateCoordinator[T], context: Any = None
        ) -> None:
            self.coordinator = coordinator
            self.coordinator_context = context
            self.hass: HomeAssistant | None = None
            self.entity_id: str | None = None
            self.written_states: int = 0

        @property
        def available(self) -> bool:
            return self.coordinator.last_update_success

        @callback
        def _handle_coordinator_update(self) -> None:
            self.async_write_ha_state()

        @callback
        def async_write_ha_state(self) -> None:
            self.written_states += 1

        async def async_will_remove_from_hass(self) -> None:
            return None

    def _load_component_translations(
        language: str, category: str, components: set[str] | None
    ) -> dict[str, str]:
        if components is not None and "ring_doorbell_2way" not in components:
            return {}
        base_dir = (
            Path(__file__).resolve().parent.parent
            / "custom_components"
            / "ring_doorbell_2way"
        )
        lang_file = base_dir / "translations" / f"{language}.json"
        if not lang_file.is_file():
            lang_file = base_dir / "strings.json"
        if not lang_file.is_file():
            return {}
        data = json.loads(lang_file.read_text(encoding="utf-8"))
        section = data.get(category)
        if not isinstance(section, dict):
            return {}

        flattened: dict[str, str] = {}

        def _walk(node: dict[str, Any], prefix: str) -> None:
            for key, value in node.items():
                full_key = f"{prefix}.{key}"
                if isinstance(value, dict):
                    _walk(value, full_key)
                elif isinstance(value, str):
                    flattened[full_key] = value

        _walk(section, f"component.ring_doorbell_2way.{category}")
        return flattened

    async def async_get_translations(
        hass: HomeAssistant,
        language: str,
        category: str,
        integrations: Any = None,
        config_flow: bool | None = None,
    ) -> dict[str, str]:
        components = set(integrations) if integrations is not None else None
        return _load_component_translations(language, category, components)

    def async_get_cached_translations(
        hass: HomeAssistant,
        language: str,
        category: str,
        integration: str | None = None,
    ) -> dict[str, str]:
        components = {integration} if integration else None
        return _load_component_translations(language, category, components)

    ha_tr.async_get_translations = async_get_translations  # type: ignore[attr-defined]
    ha_tr.async_get_cached_translations = async_get_cached_translations  # type: ignore[attr-defined]

    ha_uc.DataUpdateCoordinator = DataUpdateCoordinator  # type: ignore[attr-defined]
    ha_uc.CoordinatorEntity = CoordinatorEntity  # type: ignore[attr-defined]

    class CameraEntityFeature(IntFlag):
        ON_OFF = 1
        STREAM = 2

    @dataclass(frozen=True, kw_only=True)
    class CameraEntityCapabilities:
        two_way_audio: bool = False

    @dataclass(frozen=True)
    class WebRTCAnswer:
        answer: str

    @dataclass(frozen=True)
    class WebRTCCandidate:
        candidate: RTCIceCandidateInit

    @dataclass(frozen=True)
    class WebRTCError:
        code: str
        message: str

    WebRTCSendMessage = Callable[[Any], None]

    class Camera:
        _attr_brand: str | None = None
        _attr_camera_entity_capabilities = CameraEntityCapabilities()
        _attr_is_streaming: bool = False
        _attr_model: str | None = None
        _attr_supported_features: CameraEntityFeature = CameraEntityFeature(0)

        def __init__(self) -> None:
            self._supports_native_async_webrtc = (
                type(self).async_handle_async_webrtc_offer
                != Camera.async_handle_async_webrtc_offer
            )

        @property
        def supported_features(self) -> CameraEntityFeature:
            return self._attr_supported_features

        @property
        def is_streaming(self) -> bool:
            return self._attr_is_streaming

        @property
        def camera_entity_capabilities(self) -> CameraEntityCapabilities:
            return self._attr_camera_entity_capabilities

        async def async_handle_async_webrtc_offer(
            self, offer_sdp: str, session_id: str, send_message: WebRTCSendMessage
        ) -> None:
            raise HomeAssistantError("Camera does not support WebRTC")

        async def async_on_webrtc_candidate(
            self, session_id: str, candidate: RTCIceCandidateInit
        ) -> None:
            raise HomeAssistantError("Cannot handle WebRTC candidate")

        @callback
        def close_webrtc_session(self, session_id: str) -> None:
            return None

    ha_camera.Camera = Camera  # type: ignore[attr-defined]
    ha_camera.CameraEntityCapabilities = CameraEntityCapabilities  # type: ignore[attr-defined]
    ha_camera.CameraEntityFeature = CameraEntityFeature  # type: ignore[attr-defined]
    ha_camera.WebRTCAnswer = WebRTCAnswer  # type: ignore[attr-defined]
    ha_camera.WebRTCCandidate = WebRTCCandidate  # type: ignore[attr-defined]
    ha_camera.WebRTCError = WebRTCError  # type: ignore[attr-defined]
    ha_camera.WebRTCSendMessage = WebRTCSendMessage  # type: ignore[attr-defined]

    sys.modules["homeassistant"] = ha_mod
    sys.modules["homeassistant.const"] = ha_const
    sys.modules["homeassistant.core"] = ha_core
    sys.modules["homeassistant.exceptions"] = ha_exc
    sys.modules["homeassistant.config_entries"] = ha_ce
    sys.modules["homeassistant.helpers"] = ha_helpers
    sys.modules["homeassistant.helpers.device_registry"] = ha_dr
    sys.modules["homeassistant.helpers.entity_platform"] = ha_ep
    sys.modules["homeassistant.helpers.selector"] = ha_sel
    sys.modules["homeassistant.helpers.translation"] = ha_tr
    sys.modules["homeassistant.helpers.update_coordinator"] = ha_uc
    sys.modules["homeassistant.components"] = ha_components
    sys.modules["homeassistant.components.camera"] = ha_camera

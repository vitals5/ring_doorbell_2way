"""Ring Doorbell Two-Way Audio custom integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryError,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_INCLUDE_CAMERAS,
    CONF_RING_ENTRY_ID,
    DEFAULT_INCLUDE_CAMERAS,
    DOMAIN,
    PLATFORMS,
    RING_DOMAIN,
)

if TYPE_CHECKING:
    from ring_doorbell import Ring, RingDevices

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class RingTwoWayRuntimeData:
    """Runtime data shared between integration setup and entity platforms."""

    ring_entry_id: str
    ring_entry: ConfigEntry[Any]
    ring_api: Ring
    devices_coordinator: DataUpdateCoordinator[RingDevices]
    include_cameras: bool
    exception_translations: dict[str, str] = field(default_factory=dict)


type RingTwoWayConfigEntry = ConfigEntry[RingTwoWayRuntimeData]


def resolve_ring_entry(
    hass: HomeAssistant, ring_entry_id: str | None
) -> ConfigEntry[Any] | None:
    """Find the official Ring config entry linked to this integration."""
    if ring_entry_id:
        entry = hass.config_entries.async_get_entry(ring_entry_id)
        if entry is not None and entry.domain == RING_DOMAIN:
            return entry
        return None

    ring_entries = hass.config_entries.async_entries(RING_DOMAIN)
    return ring_entries[0] if ring_entries else None


def _extract_ring_runtime(
    hass: HomeAssistant, ring_entry: ConfigEntry[Any]
) -> tuple[Ring, DataUpdateCoordinator[RingDevices]] | None:
    """Extract the active Ring API client and device coordinator."""
    ring_data = getattr(ring_entry, "runtime_data", None)
    if ring_data is not None:
        ring_api = getattr(ring_data, "api", None)
        coordinator = getattr(ring_data, "devices_coordinator", None)
        if ring_api is not None and coordinator is not None:
            return ring_api, coordinator

    # Fallback for alternative or legacy Ring storage layouts inside hass.data.
    domain_data = hass.data.get(RING_DOMAIN)
    if domain_data is not None:
        candidate = (
            domain_data.get(ring_entry.entry_id)
            if isinstance(domain_data, dict)
            else domain_data
        )
        if isinstance(candidate, dict):
            ring_api = candidate.get("api")
            coordinator = candidate.get("devices_coordinator")
        elif candidate is not None:
            ring_api = getattr(candidate, "api", None)
            coordinator = getattr(candidate, "devices_coordinator", None)
        else:
            ring_api = None
            coordinator = None
        if ring_api is not None and coordinator is not None:
            return ring_api, coordinator

    return None


async def async_setup_entry(
    hass: HomeAssistant, entry: RingTwoWayConfigEntry
) -> None:
    """Set up Ring Doorbell Two-Way Audio from a config entry."""
    ring_entry_id: str | None = entry.data.get(CONF_RING_ENTRY_ID)
    ring_entry = resolve_ring_entry(hass, ring_entry_id)
    if ring_entry is None:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="ring_not_configured",
        )

    if ring_entry.state is not ConfigEntryState.LOADED:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="ring_not_ready",
        )

    extracted = _extract_ring_runtime(hass, ring_entry)
    if extracted is None:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="ring_not_ready",
        )

    ring_api, devices_coordinator = extracted
    include_cameras = bool(
        entry.options.get(
            CONF_INCLUDE_CAMERAS,
            entry.data.get(CONF_INCLUDE_CAMERAS, DEFAULT_INCLUDE_CAMERAS),
        )
    )

    _LOGGER.debug(
        "Linking %s entry %s to Ring entry %s (include_cameras=%s)",
        DOMAIN,
        entry.entry_id,
        ring_entry.entry_id,
        include_cameras,
    )

    language = getattr(getattr(hass, "config", None), "language", None) or "en"
    exception_translations: dict[str, str] = {}
    try:
        exception_translations = await async_get_translations(
            hass, language, "exceptions", {DOMAIN}
        )
    except (HomeAssistantError, OSError, ValueError) as err:
        _LOGGER.debug("Failed loading %s exception translations: %s", DOMAIN, err)

    entry.runtime_data = RingTwoWayRuntimeData(
        ring_entry_id=ring_entry.entry_id,
        ring_entry=ring_entry,
        ring_api=ring_api,
        devices_coordinator=devices_coordinator,
        include_cameras=include_cameras,
        exception_translations=exception_translations,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant, entry: RingTwoWayConfigEntry
) -> None:
    """Unload a Ring Doorbell Two-Way Audio config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)

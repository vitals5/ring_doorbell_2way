"""Unit tests for integration setup and teardown in __init__.py."""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from tests.ha_stubs import install_stubs

install_stubs()

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from ring_doorbell import Ring, RingDevices

from custom_components.ring_doorbell_2way import async_setup_entry, async_unload_entry
from custom_components.ring_doorbell_2way.const import (
    CONF_INCLUDE_CAMERAS,
    CONF_RING_ENTRY_ID,
    DOMAIN,
    RING_DOMAIN,
)


@dataclass
class _FakeRingData:
    api: Ring
    devices: RingDevices
    devices_coordinator: DataUpdateCoordinator[RingDevices]


class TestInit(unittest.IsolatedAsyncioTestCase):
    """Test cases for async_setup_entry and async_unload_entry."""

    async def test_setup_entry_succeeds_from_ring_runtime_data(self) -> None:
        """Integration links to official Ring runtime_data and forwards camera setup."""
        hass = HomeAssistant()
        devices = RingDevices()
        coordinator = DataUpdateCoordinator(devices)
        ring_api = Ring()
        ring_entry = ConfigEntry(
            domain=RING_DOMAIN,
            entry_id="ring_1",
            state=ConfigEntryState.LOADED,
            runtime_data=_FakeRingData(
                api=ring_api,
                devices=devices,
                devices_coordinator=coordinator,
            ),
        )
        hass.config_entries.add(ring_entry)

        entry = ConfigEntry(
            domain=DOMAIN,
            entry_id="twoway_1",
            data={CONF_RING_ENTRY_ID: "ring_1"},
            options={CONF_INCLUDE_CAMERAS: True},
        )
        await async_setup_entry(hass, entry)

        self.assertIsNotNone(entry.runtime_data)
        assert entry.runtime_data is not None
        self.assertEqual(entry.runtime_data.ring_entry_id, "ring_1")
        self.assertIs(entry.runtime_data.ring_api, ring_api)
        self.assertIs(entry.runtime_data.devices_coordinator, coordinator)
        self.assertTrue(entry.runtime_data.include_cameras)
        self.assertEqual(hass.config_entries.forwarded, [(entry, [Platform.CAMERA])])

        await async_unload_entry(hass, entry)
        self.assertEqual(hass.config_entries.unloaded, [(entry, [Platform.CAMERA])])

    async def test_setup_entry_missing_ring_raises_config_entry_error(self) -> None:
        """Missing Ring config entry raises ConfigEntryError."""
        hass = HomeAssistant()
        entry = ConfigEntry(
            domain=DOMAIN,
            entry_id="twoway_1",
            data={CONF_RING_ENTRY_ID: "missing"},
        )
        with self.assertRaises(ConfigEntryError):
            await async_setup_entry(hass, entry)

    async def test_setup_entry_unloaded_ring_raises_not_ready(self) -> None:
        """Ring entry not yet loaded raises ConfigEntryNotReady."""
        hass = HomeAssistant()
        hass.config_entries.add(
            ConfigEntry(
                domain=RING_DOMAIN,
                entry_id="ring_1",
                state=ConfigEntryState.NOT_LOADED,
            )
        )
        entry = ConfigEntry(
            domain=DOMAIN,
            entry_id="twoway_1",
            data={CONF_RING_ENTRY_ID: "ring_1"},
        )
        with self.assertRaises(ConfigEntryNotReady):
            await async_setup_entry(hass, entry)


if __name__ == "__main__":
    unittest.main()

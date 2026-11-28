"""Unit tests for the Ring Doorbell Two-Way Audio config and options flow."""

from __future__ import annotations

import unittest

from tests.ha_stubs import install_stubs

install_stubs()

from homeassistant.config_entries import AbortFlow, ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.ring_doorbell_2way.config_flow import (
    RingDoorbellTwoWayConfigFlow,
    RingDoorbellTwoWayOptionsFlow,
)
from custom_components.ring_doorbell_2way.const import (
    CONF_INCLUDE_CAMERAS,
    CONF_RING_ENTRY_ID,
    DOMAIN,
    RING_DOMAIN,
)


class TestConfigFlow(unittest.IsolatedAsyncioTestCase):
    """Test cases for config and options flow."""

    def _create_flow(self, hass: HomeAssistant) -> RingDoorbellTwoWayConfigFlow:
        flow = RingDoorbellTwoWayConfigFlow()
        flow.hass = hass
        return flow

    async def test_abort_when_official_ring_missing(self) -> None:
        """Flow aborts cleanly when no official Ring integration is configured."""
        hass = HomeAssistant()
        flow = self._create_flow(hass)

        result = await flow.async_step_user()
        self.assertEqual(result["type"], "abort")
        self.assertEqual(result["reason"], "ring_not_configured")

    async def test_single_ring_account_setup_and_duplicate_abort(self) -> None:
        """Single Ring account shows form without ring selector and prevents duplicates."""
        hass = HomeAssistant()
        ring_entry = ConfigEntry(
            domain=RING_DOMAIN, entry_id="ring_entry_1", title="user@example.com"
        )
        hass.config_entries.add(ring_entry)

        flow = self._create_flow(hass)
        form = await flow.async_step_user()
        self.assertEqual(form["type"], "form")
        self.assertEqual(form["step_id"], "user")
        schema_keys = {k.schema for k in form["data_schema"].schema}
        self.assertEqual(schema_keys, {CONF_INCLUDE_CAMERAS})

        created = await flow.async_step_user({CONF_INCLUDE_CAMERAS: True})
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["data"], {CONF_RING_ENTRY_ID: "ring_entry_1"})
        self.assertEqual(created["options"], {CONF_INCLUDE_CAMERAS: True})

        hass.config_entries.add(
            ConfigEntry(
                domain=DOMAIN,
                entry_id="twoway_1",
                unique_id="ring_entry_1",
                data={CONF_RING_ENTRY_ID: "ring_entry_1"},
            )
        )
        flow_dup = self._create_flow(hass)
        dup_result = await flow_dup.async_step_user()
        self.assertEqual(dup_result["type"], "abort")
        self.assertEqual(dup_result["reason"], "already_configured")

    async def test_multi_ring_account_selector_and_invalid_selection(self) -> None:
        """Multiple Ring accounts expose a dropdown selector and validate input."""
        hass = HomeAssistant()
        hass.config_entries.add(
            ConfigEntry(domain=RING_DOMAIN, entry_id="ring_a", title="Home A")
        )
        hass.config_entries.add(
            ConfigEntry(domain=RING_DOMAIN, entry_id="ring_b", title="Home B")
        )

        flow = self._create_flow(hass)
        form = await flow.async_step_user()
        schema_keys = {k.schema for k in form["data_schema"].schema}
        self.assertEqual(schema_keys, {CONF_RING_ENTRY_ID, CONF_INCLUDE_CAMERAS})

        bad = await flow.async_step_user(
            {CONF_RING_ENTRY_ID: "nonexistent", CONF_INCLUDE_CAMERAS: False}
        )
        self.assertEqual(bad["type"], "form")
        self.assertEqual(bad["errors"], {"base": "ring_entry_not_found"})

        created = await flow.async_step_user(
            {CONF_RING_ENTRY_ID: "ring_b", CONF_INCLUDE_CAMERAS: False}
        )
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["data"], {CONF_RING_ENTRY_ID: "ring_b"})
        self.assertEqual(created["title"], "Home B")

        # Direct duplicate check via unique_id abort guard.
        hass.config_entries.add(
            ConfigEntry(domain=DOMAIN, entry_id="twoway_b", unique_id="ring_b")
        )
        flow_check = self._create_flow(hass)
        await flow_check.async_set_unique_id("ring_b")
        with self.assertRaises(AbortFlow):
            flow_check._abort_if_unique_id_configured()

    async def test_options_flow_updates_include_cameras(self) -> None:
        """Options flow exposes and saves include_cameras without constructor overrides."""
        entry = ConfigEntry(
            domain=DOMAIN,
            entry_id="twoway_1",
            options={CONF_INCLUDE_CAMERAS: False},
        )
        options_flow = RingDoorbellTwoWayConfigFlow.async_get_options_flow(entry)
        self.assertIsInstance(options_flow, RingDoorbellTwoWayOptionsFlow)
        options_flow.config_entry = entry

        form = await options_flow.async_step_init()
        self.assertEqual(form["type"], "form")
        self.assertEqual(form["step_id"], "init")

        updated = await options_flow.async_step_init({CONF_INCLUDE_CAMERAS: True})
        self.assertEqual(updated["type"], "create_entry")
        self.assertEqual(updated["data"], {CONF_INCLUDE_CAMERAS: True})


if __name__ == "__main__":
    unittest.main()

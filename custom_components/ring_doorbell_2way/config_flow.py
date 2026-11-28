"""Config flow for the Ring Doorbell Two-Way Audio integration."""

from __future__ import annotations

from typing import Any, override

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_INCLUDE_CAMERAS,
    CONF_RING_ENTRY_ID,
    DEFAULT_INCLUDE_CAMERAS,
    DOMAIN,
    RING_DOMAIN,
)


class RingDoorbellTwoWayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Ring Doorbell Two-Way Audio."""

    VERSION = 1
    MINOR_VERSION = 1

    def _configured_ring_entry_ids(self) -> set[str]:
        """Return official Ring entry IDs already linked by this integration."""
        configured: set[str] = set()
        for existing in self._async_current_entries():
            if ring_id := existing.data.get(CONF_RING_ENTRY_ID):
                configured.add(str(ring_id))
            if existing.unique_id:
                configured.add(existing.unique_id)
        return configured

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial setup step without asking for Ring credentials."""
        ring_entries = list(self.hass.config_entries.async_entries(RING_DOMAIN))
        if not ring_entries:
            return self.async_abort(reason="ring_not_configured")

        configured_ids = self._configured_ring_entry_ids()
        available_entries = [
            entry for entry in ring_entries if entry.entry_id not in configured_ids
        ]
        if not available_entries:
            return self.async_abort(reason="already_configured")

        errors: dict[str, str] = {}
        entry_by_id = {entry.entry_id: entry for entry in available_entries}

        if user_input is not None:
            selected_id = str(
                user_input.get(CONF_RING_ENTRY_ID) or available_entries[0].entry_id
            )
            ring_entry = entry_by_id.get(selected_id)
            if ring_entry is None:
                errors["base"] = "ring_entry_not_found"
            else:
                await self.async_set_unique_id(ring_entry.entry_id)
                self._abort_if_unique_id_configured()

                include_cameras = bool(
                    user_input.get(CONF_INCLUDE_CAMERAS, DEFAULT_INCLUDE_CAMERAS)
                )
                title = (
                    f"Ring Two-Way Audio ({ring_entry.title})"
                    if ring_entry.title
                    else "Ring Doorbell Two-Way Audio"
                )
                return self.async_create_entry(
                    title=title,
                    data={CONF_RING_ENTRY_ID: ring_entry.entry_id},
                    options={CONF_INCLUDE_CAMERAS: include_cameras},
                )

        schema_fields: dict[Any, Any] = {}
        if len(available_entries) > 1:
            schema_fields[
                probatio.Required(
                    CONF_RING_ENTRY_ID,
                    default=available_entries[0].entry_id,
                )
            ] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value=entry.entry_id,
                            label=entry.title or entry.entry_id,
                        )
                        for entry in available_entries
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )

        schema_fields[
            probatio.Optional(
                CONF_INCLUDE_CAMERAS,
                default=DEFAULT_INCLUDE_CAMERAS,
            )
        ] = selector.BooleanSelector()

        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(schema_fields),
            errors=errors,
            description_placeholders={
                "account": available_entries[0].title or "Ring",
            },
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: ConfigEntry[Any],
    ) -> RingDoorbellTwoWayOptionsFlow:
        """Create the options flow handler."""
        return RingDoorbellTwoWayOptionsFlow()


class RingDoorbellTwoWayOptionsFlow(OptionsFlowWithReload):
    """Handle options for Ring Doorbell Two-Way Audio."""

    @override
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage integration options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current_include_cameras = bool(
            self.config_entry.options.get(
                CONF_INCLUDE_CAMERAS, DEFAULT_INCLUDE_CAMERAS
            )
        )
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_INCLUDE_CAMERAS,
                        default=current_include_cameras,
                    ): selector.BooleanSelector(),
                }
            ),
        )

"""Config flow: Home Assistant discovers probes and station, the user confirms."""

from typing import Any

import probatio

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .const import (
    CHANNELS,
    CONF_CONNECTION,
    CONF_STATION,
    DOMAIN,
    SERVICE_DATA_UUID,
    STATION_NAME_PREFIX,
    channel_key,
    probe_name,
    station_name,
)
from .parser import parse
from .station import EasyCheckConfigEntry


def _channel_schema(hass: HomeAssistant) -> probatio.Schema:
    """One optional probe per station channel."""
    probes = SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=entry.data[CONF_ADDRESS], label=entry.title)
                for entry in hass.config_entries.async_entries(
                    DOMAIN, include_ignore=False
                )
                if not entry.data.get(CONF_STATION)
            ]
        )
    )
    return probatio.Schema(
        {probatio.Optional(channel_key(c)): probes for c in CHANNELS}
    )


def _errors(user_input: dict[str, Any]) -> dict[str, str]:
    """A probe can only be on one channel."""
    addresses = list(user_input.values())
    if len(set(addresses)) != len(addresses):
        return {"base": "duplicate_probe"}
    return {}


class EasyCheckConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per probe and one for the station."""

    VERSION = 1

    _name: str

    @staticmethod
    @callback
    def async_supports_options_flow(config_entry: EasyCheckConfigEntry) -> bool:
        """Only the station has options."""
        return bool(config_entry.data.get(CONF_STATION))

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: EasyCheckConfigEntry,
    ) -> "StationOptionsFlow":
        """Change the assignment of the probes."""
        return StationOptionsFlow()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a discovered probe or station."""
        address = discovery_info.address
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()
        if discovery_info.name.startswith(STATION_NAME_PREFIX):
            self._name = station_name(address)
            self.context["title_placeholders"] = {"name": self._name}
            return await self.async_step_station()
        if parse(address, discovery_info.service_data.get(SERVICE_DATA_UUID)) is None:
            return self.async_abort(reason="not_supported")
        self._name = probe_name(address)
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm adding the probe."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._name, data={CONF_ADDRESS: self.unique_id}
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": self._name},
        )

    async def async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm adding the station and assign the probes."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := _errors(user_input)):
            return self.async_create_entry(
                title=self._name,
                data={CONF_ADDRESS: self.unique_id, CONF_STATION: True},
                options=user_input,
            )
        return self.async_show_form(
            step_id="station",
            data_schema=self.add_suggested_values_to_schema(
                _channel_schema(self.hass), user_input
            ),
            errors=errors,
            description_placeholders={"name": self._name},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """There is nothing to enter by hand."""
        return self.async_abort(reason="discovery_only")


class StationOptionsFlow(OptionsFlowWithReload):
    """Assign the probes to the channels of the station."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and save the assignment."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := _errors(user_input)):
            kept = {
                key: value
                for key, value in self.config_entry.options.items()
                if key == CONF_CONNECTION
            }
            return self.async_create_entry(data={**kept, **user_input})
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _channel_schema(self.hass), user_input or self.config_entry.options
            ),
            errors=errors,
        )

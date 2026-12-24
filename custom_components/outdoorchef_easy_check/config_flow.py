"""Config flow: Home Assistant discovers the probes, the user only confirms."""

from typing import Any

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import DOMAIN, SERVICE_DATA_UUID, probe_name
from .parser import parse


class EasyCheckConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per probe."""

    VERSION = 1

    _name: str

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a discovered probe."""
        address = discovery_info.address
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()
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

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """There is nothing to enter by hand."""
        return self.async_abort(reason="discovery_only")

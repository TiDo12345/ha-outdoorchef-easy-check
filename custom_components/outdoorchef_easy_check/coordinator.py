"""Receives the advertisements of one probe without connecting to it."""

import logging

from homeassistant.components.bluetooth import (
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_last_service_info,
)
from homeassistant.components.bluetooth.passive_update_coordinator import (
    PassiveBluetoothDataUpdateCoordinator,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import SERVICE_DATA_UUID
from .parser import Reading, parse

_LOGGER = logging.getLogger(__name__)

type EasyCheckConfigEntry = ConfigEntry[EasyCheckCoordinator]


class EasyCheckCoordinator(PassiveBluetoothDataUpdateCoordinator):
    """Holds the latest reading of one probe."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        """Start with the last packet if Home Assistant already has one."""
        super().__init__(hass, _LOGGER, address, BluetoothScanningMode.PASSIVE)
        self.reading: Reading | None = None
        if info := async_last_service_info(hass, address, connectable=False):
            self._update_reading(info)

    def _update_reading(self, info: BluetoothServiceInfoBleak) -> None:
        reading = parse(self.address, info.service_data.get(SERVICE_DATA_UUID))
        if reading is not None:
            self.reading = reading

    @callback
    def _async_handle_bluetooth_event(
        self, service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        """Parse the packet, then update the sensors."""
        self._update_reading(service_info)
        super()._async_handle_bluetooth_event(service_info, change)

"""Receives the advertisements of one probe without connecting to it.

If the station relays the probe, its readings are used as well. The probe then
stays available where its own advertisements no longer arrive.
"""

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
from homeassistant.core import HomeAssistant, callback

from .const import SERVICE_DATA_UUID
from .parser import Reading, parse

_LOGGER = logging.getLogger(__name__)


class EasyCheckCoordinator(PassiveBluetoothDataUpdateCoordinator):
    """Holds the latest reading of one probe."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        """Start with the last packet if Home Assistant already has one."""
        super().__init__(hass, _LOGGER, address, BluetoothScanningMode.PASSIVE)
        self.reading: Reading | None = None
        self._via_station = False
        if info := async_last_service_info(hass, address, connectable=False):
            self._update_reading(info)

    @property
    def available(self) -> bool:
        """Available if received directly or through the station."""
        return super().available or self._via_station

    @callback
    def async_handle_station_reading(self, reading: Reading | None) -> None:
        """Take over a reading from the station; None if it lost the probe."""
        before = (self._via_station, self.reading)
        self._via_station = reading is not None
        if reading is not None:
            self.reading = reading
        if (self._via_station, self.reading) != before:
            self.async_update_listeners()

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

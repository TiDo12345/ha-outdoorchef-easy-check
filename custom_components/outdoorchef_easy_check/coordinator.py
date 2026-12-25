"""Receives the advertisements of one probe without connecting to it.

If the station relays the probe, its readings are used as well. The probe then
stays available where its own advertisements no longer arrive.
"""

from datetime import datetime, timedelta
import logging
from time import monotonic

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
from homeassistant.helpers.event import async_track_time_interval

from .const import SERVICE_DATA_UUID, probe_name
from .parser import Reading, parse

_LOGGER = logging.getLogger(__name__)

# A probe sends every few seconds. Home Assistant itself would keep showing the
# last temperature for up to 20 minutes after the probe has gone silent.
PROBE_TIMEOUT = 120
CHECK_INTERVAL = timedelta(seconds=30)


class EasyCheckCoordinator(PassiveBluetoothDataUpdateCoordinator):
    """Holds the latest reading of one probe."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        """Start with the last packet if Home Assistant already has one."""
        super().__init__(hass, _LOGGER, address, BluetoothScanningMode.PASSIVE)
        self.reading: Reading | None = None
        self.last_data_at = 0.0
        self._station_seen: float | None = None
        self._was_available = False
        if info := async_last_service_info(hass, address, connectable=False):
            self._update_reading(info)

    @property
    def available(self) -> bool:
        """Available if received directly or through the station."""
        if (
            self._station_seen is not None
            and monotonic() - self._station_seen < PROBE_TIMEOUT
        ):
            return True
        return self.received_directly(PROBE_TIMEOUT)

    @callback
    def received_directly(self, seconds: float) -> bool:
        """Whether the probe itself was received within this time."""
        # Unchanged packets do not trigger an event, but they update this time.
        info = async_last_service_info(self.hass, self.address, connectable=False)
        return (
            info is not None
            and monotonic() - info.time < seconds
            # Otherwise an unknown packet would keep the last temperature alive.
            and parse(self.address, info.service_data.get(SERVICE_DATA_UUID))
            is not None
        )

    @callback
    def _async_start(self) -> None:
        """Also check regularly whether the probe went silent or came back."""
        super()._async_start()
        self._was_available = self.available
        self._on_stop.append(
            async_track_time_interval(self.hass, self._check_available, CHECK_INTERVAL)
        )

    @callback
    def _check_available(self, _: datetime) -> None:
        before = (self._was_available, self.reading)
        # The same packet as before the station took over does not trigger an event.
        info = async_last_service_info(self.hass, self.address, connectable=False)
        if info is not None and info.time > self.last_data_at:
            self._update_reading(info)
        self._note_available()
        if (self._was_available, self.reading) != before:
            self.async_update_listeners()

    @callback
    def _note_available(self) -> None:
        """Remember the availability; log only when it changes."""
        available = self.available
        if available != self._was_available:
            _LOGGER.info(
                "%s is %s",
                probe_name(self.address),
                "available again" if available else "unavailable",
            )
        self._was_available = available

    @callback
    def async_handle_station_reading(self, reading: Reading | None) -> None:
        """Take over a reading from the station; None if it lost the probe."""
        before = (self.available, self.reading)
        self._station_seen = None if reading is None else monotonic()
        if reading is not None:
            self.reading = reading
            self.last_data_at = monotonic()
        if (self.available, self.reading) != before:
            self._note_available()
            self.async_update_listeners()

    def _update_reading(self, info: BluetoothServiceInfoBleak) -> None:
        reading = parse(self.address, info.service_data.get(SERVICE_DATA_UUID))
        if reading is not None:
            self.reading = reading
            self.last_data_at = info.time

    @callback
    def _async_handle_bluetooth_event(
        self, service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        """Parse the packet, then update the sensors."""
        self._update_reading(service_info)
        super()._async_handle_bluetooth_event(service_info, change)

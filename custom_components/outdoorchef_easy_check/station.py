"""Keeps a connection to the charging station, which relays all four probes."""

import asyncio
from collections.abc import Callable
import logging
from time import monotonic

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CHANNELS, DOMAIN, STATION_NOTIFY_UUID, channel_key, station_name
from .parser import Reading, StationUpdate, parse_station

_LOGGER = logging.getLogger(__name__)

RECONNECT_SECONDS = 15
# A probe sends about once per second while the station receives it.
CHANNEL_TIMEOUT = 30
# The station itself reports every second. Silence means a dead connection.
STATION_TIMEOUT = 60


class StationCoordinator(DataUpdateCoordinator[None]):
    """Holds the latest values of the station and passes on the probe readings."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Prepare; the connection is made in the background."""
        self.address: str = entry.data[CONF_ADDRESS]
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=station_name(self.address)
        )
        self.voltage: float | None = None
        self.readings: dict[int, Reading] = {}
        self.probes: dict[int, str] = {
            channel: address
            for channel in CHANNELS
            if (address := entry.options.get(channel_key(channel)))
        }
        self._channel_seen: dict[int, float] = {}
        self._last_data = 0.0

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Connect in the background until the entry is unloaded."""
        task = self.config_entry.async_create_background_task(
            self.hass, self._run(), f"{self.name} connection"
        )

        @callback
        def stop() -> None:
            task.cancel()

        return stop

    async def _async_update_data(self) -> None:
        """Nothing to poll, the station sends by itself."""

    async def _run(self) -> None:
        """Connect again whenever the connection is lost."""
        while True:
            try:
                await self._connect_and_listen()
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("%s: connection failed: %s", self.name, err)
            await asyncio.sleep(RECONNECT_SECONDS)

    async def _connect_and_listen(self) -> None:
        """Stay connected until the station leaves or goes silent."""
        device = async_ble_device_from_address(self.hass, self.address, True)
        if device is None:
            return
        disconnected = asyncio.Event()
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.name,
            disconnected_callback=lambda _: disconnected.set(),
        )
        try:
            self._last_data = monotonic()
            await client.start_notify(STATION_NOTIFY_UUID, self._handle_notification)
            _LOGGER.debug("%s: connected", self.name)
            while monotonic() - self._last_data < STATION_TIMEOUT:
                try:
                    async with asyncio.timeout(CHANNEL_TIMEOUT):
                        await disconnected.wait()
                    break
                except TimeoutError:
                    continue
        finally:
            self._clear()
            await client.disconnect()

    @callback
    def _handle_notification(self, _: BleakGATTCharacteristic, data: bytearray) -> None:
        self.async_handle_data(bytes(data))

    @callback
    def async_handle_data(self, data: bytes) -> None:
        """Take over one notification; write states only if something changed."""
        if (update := parse_station(data)) is None:
            return
        now = self._last_data = monotonic()
        before = (self.voltage, dict(self.readings))
        self._apply(update, now)
        if (self.voltage, self.readings) != before:
            self.async_update_listeners()

    @callback
    def _apply(self, update: StationUpdate, now: float) -> None:
        if update.voltage is not None:
            self.voltage = update.voltage
        for channel, reading in update.readings.items():
            self._channel_seen[channel] = now
            if self.readings.get(channel) != reading:
                self.readings[channel] = reading
            self._pass_on(channel, reading)
        for channel, seen in list(self._channel_seen.items()):
            if now - seen > CHANNEL_TIMEOUT:
                self._drop(channel)

    @callback
    def _drop(self, channel: int) -> None:
        self._channel_seen.pop(channel, None)
        self.readings.pop(channel, None)
        self._pass_on(channel, None)

    @callback
    def _clear(self) -> None:
        """Forget everything when the connection is gone."""
        self.voltage = None
        for channel in list(self.readings):
            self._drop(channel)
        self.async_update_listeners()

    @callback
    def _pass_on(self, channel: int, reading: Reading | None) -> None:
        """Give the reading to the probe assigned to this channel."""
        if (address := self.probes.get(channel)) is None:
            return
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, address
        )
        if entry is not None and entry.state is ConfigEntryState.LOADED:
            handler: Callable[[Reading | None], None] = (
                entry.runtime_data.async_handle_station_reading
            )
            handler(reading)

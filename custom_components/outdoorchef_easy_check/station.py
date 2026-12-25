"""Connects to the charging station, which relays all four probes.

The station accepts one connection at a time, so a permanent connection locks out
the manufacturer's app. In automatic mode the station is therefore only connected
while a probe outside the charger is not received directly, plus a few seconds now
and then to read which probes are in use and their target temperatures.
"""

import asyncio
from contextlib import suppress
import logging
from time import monotonic

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components.bluetooth import (
    async_ble_device_from_address,
    async_last_service_info,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CHANNELS,
    CONF_CONNECTION,
    CONNECTION_ALWAYS,
    CONNECTION_AUTO,
    CONNECTION_OFF,
    DOMAIN,
    STATION_HARDWARE_UUID,
    STATION_NOTIFY_UUID,
    STATION_SOFTWARE_UUID,
    STATION_WRITE_UUID,
    channel_key,
    station_name,
)
from .coordinator import EasyCheckCoordinator
from .parser import (
    COMMAND_CONFIRMED,
    Reading,
    StationUpdate,
    parse_station,
    target_command,
)

_LOGGER = logging.getLogger(__name__)

# Wait longer after each failed attempt, so that a station with a weak signal does
# not keep the Bluetooth adapter busy.
RECONNECT_SECONDS = 15
MAX_RECONNECT_SECONDS = 120
SUBSCRIBE_TIMEOUT = 20
DISCONNECT_TIMEOUT = 10
VERSION_TIMEOUT = 10
POLL_SECONDS = 5
# A probe sends about once per second while the station receives it.
CHANNEL_TIMEOUT = 30
# The station itself reports every second. Silence means a dead connection.
STATION_TIMEOUT = 60
# The signal strength changes every second. Smaller changes are ignored.
SIGNAL_STEP = 5

# Automatic mode: a probe counts as out of direct range after this time. Shorter
# than the time after which it becomes unavailable, so there is no gap.
DIRECT_TIMEOUT = 60
# Stay connected for this long after all probes are received directly again.
RELEASE_SECONDS = 60
# Without another reason, look at the station this often.
CHECK_SECONDS = 600
# The station advertises while nobody is connected and a probe is in use.
PRESENT_SECONDS = 30
ABSENT_SECONDS = 60

# Commands can get lost: repeat them until the station confirms.
COMMAND_TIMEOUT = 40
CONFIRM_TIMEOUT = 2
# Send a command even if the status after connecting got lost.
STATUS_SECONDS = 10

# Kinds of notifications to keep for the diagnostics.
MAX_FRAMES = 32


type EasyCheckConfigEntry = ConfigEntry[EasyCheckCoordinator | StationCoordinator]


class StationCoordinator(DataUpdateCoordinator[None]):
    """Holds the latest values of the station and passes on the probe readings."""

    config_entry: EasyCheckConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EasyCheckConfigEntry) -> None:
        """Prepare; the connection is made in the background."""
        self.address: str = entry.data[CONF_ADDRESS]
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=station_name(self.address)
        )
        self.connection: str = entry.options.get(CONF_CONNECTION, CONNECTION_AUTO)
        self.voltage: float | None = None
        self._logged_unavailable = False
        self.readings: dict[int, Reading] = {}
        # Signal strength of the probes, measured by the station.
        self.signals: dict[int, int] = {}
        # Last known; unlike _in_use, it is kept when connecting again.
        self.in_use: dict[int, bool] = {}
        self.targets: dict[int, float | None] = {}
        self.probes: dict[int, str] = {
            channel: address
            for channel in CHANNELS
            if (address := entry.options.get(channel_key(channel)))
        }
        self._in_use: dict[int, bool] = {}
        self._channel_seen: dict[int, float] = {}
        self._last_data = 0.0
        self._version_known = False
        self._disconnected_at = 0.0
        self._check_at = 0.0
        self._wake = asyncio.Event()
        self._ready = asyncio.Event()
        self._client: BleakClientWithServiceCache | None = None
        # Whether the station relays the probes right now.
        self.connected = False
        self._command_lock = asyncio.Lock()
        self._command_waiting = False
        self._reread = False
        self._confirmed = asyncio.Event()
        self._failures = 0
        self._task: asyncio.Task[None] | None = None
        # Last notification of each kind, for the diagnostics.
        self.frames: dict[str, bytes] = {}

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Connect in the background until the entry is unloaded."""
        self._task = task = self.config_entry.async_create_background_task(
            self.hass, self._run(), f"{self.name} connection"
        )

        @callback
        def stop() -> None:
            task.cancel()

        return stop

    async def async_stop(self) -> None:
        """Disconnect and wait for it: the station accepts one connection only."""
        if self._task is not None:
            self._task.cancel()
            await asyncio.wait({self._task}, timeout=DISCONNECT_TIMEOUT + 5)

    @property
    def last_data_at(self) -> float:
        """Time of the last packet or notification; 0 if there was none."""
        info = async_last_service_info(self.hass, self.address, connectable=True)
        return max(info.time if info else 0.0, self._last_data)

    async def _async_update_data(self) -> None:
        """Nothing to poll, the station sends by itself."""

    @callback
    def async_set_connection(self, connection: str) -> None:
        """Change when to connect, and remember it."""
        self.connection = connection
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options={**self.config_entry.options, CONF_CONNECTION: connection},
        )
        self._check_at = 0.0
        self._wake.set()
        self.async_update_listeners()

    async def async_set_target(self, channel: int, target: float | None) -> None:
        """Store a target temperature in the station; None removes it."""
        if self.connection == CONNECTION_OFF:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="connection_off"
            )
        async with self._command_lock:
            self._command_waiting = True
            self._wake.set()
            repeated = False
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT):
                    while not await self._send(target_command(channel, target)):
                        repeated = True
                if repeated:
                    # A late confirmation must not count for the next command.
                    await asyncio.sleep(CONFIRM_TIMEOUT)
            except TimeoutError as err:
                # Perhaps only the confirmation got lost: read the targets again.
                self._reread = True
                self._wake.set()
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="station_unreachable"
                ) from err
            finally:
                self._command_waiting = False
        self.targets[channel] = target
        self.async_update_listeners()

    async def _send(self, command: bytes) -> bool:
        """Send a command once; False if the station did not confirm it."""
        await self._ready.wait()
        self._confirmed.clear()
        try:
            async with asyncio.timeout(CONFIRM_TIMEOUT):
                if self._client is not None:
                    await self._client.write_gatt_char(
                        STATION_WRITE_UUID, command, response=False
                    )
                await self._confirmed.wait()
        except (BleakError, TimeoutError) as err:
            _LOGGER.debug("%s: command not confirmed: %r", self.name, err)
            await asyncio.sleep(0.5)
            return False
        return True

    async def _run(self) -> None:
        """Connect whenever the station is wanted."""
        while True:
            pause: float = POLL_SECONDS
            try:
                if self._wanted() and not await self._connect_and_listen():
                    pause = self._retry_seconds()
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("%s: connection failed: %r", self.name, err)
                pause = self._retry_seconds()
            except Exception:
                # Otherwise the station would stay disconnected until a restart.
                _LOGGER.exception("%s: unexpected error, trying again", self.name)
                pause = MAX_RECONNECT_SECONDS
            await self._pause(1 if self._command_waiting else pause)

    def _retry_seconds(self) -> float:
        """Time until the next attempt, longer after each failure in a row."""
        self._failures = min(self._failures + 1, 8)
        return min(
            RECONNECT_SECONDS * 2 ** (self._failures - 1), MAX_RECONNECT_SECONDS
        )

    async def _pause(self, seconds: float) -> None:
        """Wait, but not longer than until something happens."""
        with suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                await self._wake.wait()
        self._wake.clear()

    @callback
    def _wanted(self) -> bool:
        """Decide whether to connect now."""
        now = monotonic()
        info = async_last_service_info(self.hass, self.address, connectable=True)
        advertised = info.time if info else 0.0
        if now - max(advertised, self._disconnected_at) > ABSENT_SECONDS:
            # Switched off, or in use by the app: look again once it is back.
            self._check_at = 0.0
            if self.voltage is not None:
                self._set_voltage(None)
                self.async_update_listeners()
        if self.connection != CONNECTION_AUTO:
            return self.connection == CONNECTION_ALWAYS
        return now - advertised < PRESENT_SECONDS and (
            self._command_waiting or now >= self._check_at or self._needed()
        )

    @callback
    def _needed(self) -> bool:
        """Whether a probe in use is only received through the station."""
        return any(
            in_use and not self._received_directly(channel)
            for channel, in_use in self._in_use.items()
        )

    @callback
    def _received_directly(self, channel: int) -> bool:
        probe = self._probe(channel)
        return probe is not None and probe.received_directly(DIRECT_TIMEOUT)

    async def _connect_and_listen(self) -> bool:
        """Listen until the connection ends; False if it failed or was lost."""
        device = async_ble_device_from_address(self.hass, self.address, True)
        if device is None:
            # Switched off, or in use by the app. This is not a failure.
            return True
        lost = listening = False

        def disconnected(_: BleakClientWithServiceCache) -> None:
            nonlocal lost
            lost = True
            if listening:
                self._wake.set()

        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.name,
            disconnected_callback=disconnected,
        )
        released = False
        try:
            self._in_use.clear()
            self._reread = False
            connected_at = self._last_data = monotonic()
            self._client = client
            async with asyncio.timeout(SUBSCRIBE_TIMEOUT):
                await client.start_notify(
                    STATION_NOTIFY_UUID, self._handle_notification
                )
            if lost:
                # With a weak signal, it can break off right away.
                return False
            _LOGGER.debug("%s: connected", self.name)
            self.connected = True
            self.async_update_listeners()
            await self._read_version(client)
            release_at = 0.0
            listening = True
            while (
                not (lost or self._reread)
                and monotonic() - self._last_data < STATION_TIMEOUT
            ):
                await self._pause(POLL_SECONDS)
                if self.connection == CONNECTION_OFF:
                    released = True
                    break
                if (
                    self._command_waiting
                    and monotonic() - connected_at >= STATUS_SECONDS
                ):
                    self._ready.set()
                if self.connection == CONNECTION_ALWAYS or not self._in_use:
                    continue
                if self._command_waiting or self._needed():
                    release_at = monotonic() + RELEASE_SECONDS
                elif monotonic() >= release_at:
                    released = True
                    break
        finally:
            listening = False
            self._client = None
            self.connected = False
            self._ready.clear()
            self._disconnected_at = monotonic()
            if released:
                self._check_at = self._disconnected_at + CHECK_SECONDS
            else:
                self._check_at = 0.0
            _LOGGER.debug(
                "%s: %s", self.name, "released" if released else "connection lost"
            )
            # In automatic mode it is kept until the station is gone for a while.
            self._clear(keep_voltage=self.connection == CONNECTION_AUTO)
            # An error here must not hide the cancellation when unloading.
            try:
                async with asyncio.timeout(DISCONNECT_TIMEOUT):
                    await client.disconnect()
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("%s: disconnecting failed: %r", self.name, err)
        return released

    async def _read_version(self, client: BleakClientWithServiceCache) -> None:
        """Show the station's versions on its device; read them only once."""
        if self._version_known:
            return
        try:
            async with asyncio.timeout(VERSION_TIMEOUT):
                software, hardware = [
                    bytes(await client.read_gatt_char(uuid))
                    .decode("ascii", "ignore")
                    .strip("\0 ")
                    or None
                    for uuid in (STATION_SOFTWARE_UUID, STATION_HARDWARE_UUID)
                ]
        except (BleakError, TimeoutError) as err:
            _LOGGER.debug("%s: version not read: %r", self.name, err)
            return
        self._version_known = True
        dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.config_entry.entry_id,
            connections={(dr.CONNECTION_BLUETOOTH, self.address)},
            sw_version=software,
            hw_version=hardware,
        )

    @callback
    def _handle_notification(self, _: BleakGATTCharacteristic, data: bytearray) -> None:
        # Notifications still arrive while disconnecting. The readings have been
        # cleared by then and must not come back.
        if self._client is not None:
            self.async_handle_data(bytes(data))

    @callback
    def async_handle_data(self, data: bytes) -> None:
        """Take over one notification; write states only if something changed."""
        kind = data[:2].hex()
        if kind in self.frames or len(self.frames) < MAX_FRAMES:
            self.frames[kind] = data
        if data == COMMAND_CONFIRMED:
            self._confirmed.set()
            return
        if (update := parse_station(data)) is None:
            return
        self._failures = 0
        now = self._last_data = monotonic()
        before = self._values()
        self._apply(update, now)
        if self._values() != before:
            self.async_update_listeners()

    @callback
    def _values(self) -> tuple[object, ...]:
        """Everything the entities show."""
        return (
            self.voltage,
            dict(self.readings),
            dict(self.targets),
            dict(self.signals),
            dict(self.in_use),
        )

    @callback
    def _apply(self, update: StationUpdate, now: float) -> None:
        if update.voltage is not None:
            self._set_voltage(update.voltage)
        self._in_use.update(update.in_use)
        self.in_use.update(update.in_use)
        for channel, signal in update.signals.items():
            shown = self.signals.get(channel)
            if shown is None or abs(signal - shown) >= SIGNAL_STEP:
                self.signals[channel] = signal
        if update.targets:
            # Sent once after connecting; only now commands make sense.
            self.targets.update(update.targets)
            self._ready.set()
        for channel, reading in update.readings.items():
            self._channel_seen[channel] = now
            if self.readings.get(channel) != reading:
                self.readings[channel] = reading
            self._pass_on(channel, reading)
        for channel, seen in list(self._channel_seen.items()):
            if now - seen > CHANNEL_TIMEOUT:
                self._drop(channel)

    @callback
    def _set_voltage(self, voltage: float | None) -> None:
        """Without a voltage the station is unavailable; log only the changes."""
        if voltage is None and self.voltage is not None:
            _LOGGER.info("%s is unavailable", self.name)
            self._logged_unavailable = True
        elif voltage is not None and self._logged_unavailable:
            _LOGGER.info("%s is available again", self.name)
            self._logged_unavailable = False
        self.voltage = voltage

    @callback
    def _drop(self, channel: int) -> None:
        self._channel_seen.pop(channel, None)
        self.readings.pop(channel, None)
        self.signals.pop(channel, None)
        self._pass_on(channel, None)

    @callback
    def _clear(self, keep_voltage: bool) -> None:
        """Forget the readings when the connection is gone."""
        if not keep_voltage:
            self._set_voltage(None)
        for channel in list(self.readings):
            self._drop(channel)
        self.async_update_listeners()

    @callback
    def _probe(self, channel: int) -> EasyCheckCoordinator | None:
        """The probe assigned to this channel, if it is set up."""
        if (address := self.probes.get(channel)) is None:
            return None
        entry: EasyCheckConfigEntry | None = (
            self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, address)
        )
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return None
        coordinator = entry.runtime_data
        return coordinator if isinstance(coordinator, EasyCheckCoordinator) else None

    @callback
    def _pass_on(self, channel: int, reading: Reading | None) -> None:
        """Give the reading to the probe assigned to this channel."""
        if (probe := self._probe(channel)) is not None:
            probe.async_handle_station_reading(reading)

"""Sensors per probe (core, ambient, battery) and for the station."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic

from homeassistant.components.bluetooth import async_last_service_info
from homeassistant.components.bluetooth.passive_update_coordinator import (
    PassiveBluetoothCoordinatorEntity,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CHANNELS, DOMAIN, probe_name
from .coordinator import PROBE_TIMEOUT, EasyCheckCoordinator
from .entity import StationEntity, station_device_info
from .parser import Reading, station_battery
from .station import StationCoordinator

# Only for the signal strength, which changes with every packet. All other
# sensors are updated as soon as there is a new value.
SCAN_INTERVAL = timedelta(seconds=30)


@dataclass(frozen=True, kw_only=True)
class EasyCheckSensorDescription(SensorEntityDescription):
    """Sensor that knows its value in the reading."""

    value_fn: Callable[[Reading], float | None]


SENSORS = (
    EasyCheckSensorDescription(
        key="core_temperature",
        translation_key="core_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda reading: reading.core_temperature,
    ),
    EasyCheckSensorDescription(
        key="ambient_temperature",
        translation_key="ambient_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda reading: reading.ambient_temperature,
    ),
    EasyCheckSensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda reading: reading.battery,
    ),
)


STATION_VOLTAGE = SensorEntityDescription(
    key="voltage",
    device_class=SensorDeviceClass.VOLTAGE,
    native_unit_of_measurement=UnitOfElectricPotential.VOLT,
    state_class=SensorStateClass.MEASUREMENT,
    entity_category=EntityCategory.DIAGNOSTIC,
    suggested_display_precision=2,
)
STATION_BATTERY = SensorEntityDescription(
    key="battery",
    device_class=SensorDeviceClass.BATTERY,
    native_unit_of_measurement=PERCENTAGE,
    state_class=SensorStateClass.MEASUREMENT,
    entity_category=EntityCategory.DIAGNOSTIC,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors of one probe or the station."""
    coordinator = entry.runtime_data
    async_add_entities([SignalSensor(coordinator)], True)
    if isinstance(coordinator, EasyCheckCoordinator):
        async_add_entities(EasyCheckSensor(coordinator, d) for d in SENSORS)
        return
    async_add_entities(
        StationSensor(coordinator, d) for d in (STATION_BATTERY, STATION_VOLTAGE)
    )
    # Channels with an assigned probe update that probe's own sensors instead.
    registry = er.async_get(hass)
    for channel in coordinator.probes:
        for d in SENSORS:
            if entity_id := registry.async_get_entity_id(
                "sensor", DOMAIN, f"{coordinator.address}_{channel}_{d.key}"
            ):
                registry.async_remove(entity_id)
    async_add_entities(
        ChannelSensor(coordinator, d, channel)
        for channel in CHANNELS
        if channel not in coordinator.probes
        for d in SENSORS
    )


def probe_device_info(address: str) -> DeviceInfo:
    """Describe the probe's device."""
    return DeviceInfo(
        connections={(CONNECTION_BLUETOOTH, address)},
        name=probe_name(address),
        manufacturer="Outdoorchef",
        model="Easy Check",
    )


class EasyCheckSensor(
    PassiveBluetoothCoordinatorEntity[EasyCheckCoordinator], SensorEntity
):
    """One value of one probe."""

    entity_description: EasyCheckSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EasyCheckCoordinator, description: EasyCheckSensorDescription
    ) -> None:
        """Attach the sensor to the probe's device."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_device_info = probe_device_info(coordinator.address)

    @property
    def native_value(self) -> float | None:
        """Last received value."""
        reading = self.coordinator.reading
        return None if reading is None else self.entity_description.value_fn(reading)


class SignalSensor(SensorEntity):
    """How well Home Assistant itself receives the probe or the station."""

    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: EasyCheckCoordinator | StationCoordinator) -> None:
        """Attach the sensor to the device of the probe or the station."""
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.address}_signal_strength"
        self._attr_device_info = (
            station_device_info(coordinator.address)
            if isinstance(coordinator, StationCoordinator)
            else probe_device_info(coordinator.address)
        )

    async def async_update(self) -> None:
        """Read the signal strength of the last packet."""
        station = isinstance(self._coordinator, StationCoordinator)
        info = async_last_service_info(
            self.hass, self._coordinator.address, connectable=station
        )
        if info is not None and monotonic() - info.time < PROBE_TIMEOUT:
            self._attr_native_value = info.rssi
        elif not (station and self._coordinator.connected):
            self._attr_native_value = None
        # The station sends no packets while it is connected: keep the last value.
        self._attr_available = self._attr_native_value is not None


class StationSensor(StationEntity, SensorEntity):
    """Battery of the station."""

    def __init__(
        self, coordinator: StationCoordinator, description: SensorEntityDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Available while the station is connected or nearby."""
        return self.coordinator.voltage is not None

    @property
    def native_value(self) -> float | None:
        """Voltage or the level derived from it."""
        voltage = self.coordinator.voltage
        if voltage is None or self.entity_description is STATION_VOLTAGE:
            return voltage
        return station_battery(voltage)


class ChannelSensor(StationEntity, SensorEntity):
    """One value of a station channel without an assigned probe."""

    entity_description: EasyCheckSensorDescription

    def __init__(
        self,
        coordinator: StationCoordinator,
        description: EasyCheckSensorDescription,
        channel: int,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, f"{channel}_{description.key}")
        self.entity_description = description
        self._channel = channel
        self._attr_translation_key = f"channel_{description.key}"
        self._attr_translation_placeholders = {"channel": str(channel)}

    @property
    def available(self) -> bool:
        """Available while the station receives the probe."""
        return self._channel in self.coordinator.readings

    @property
    def native_value(self) -> float | None:
        """Last value the station passed on."""
        reading = self.coordinator.readings.get(self._channel)
        return None if reading is None else self.entity_description.value_fn(reading)

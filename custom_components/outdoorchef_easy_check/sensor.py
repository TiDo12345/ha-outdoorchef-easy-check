"""Sensors per probe (core, ambient, battery) and for the station."""

from collections.abc import Callable
from dataclasses import dataclass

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
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CHANNELS, DOMAIN, probe_name, station_name
from .coordinator import EasyCheckCoordinator
from .parser import Reading, station_battery
from .station import StationCoordinator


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
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            name=probe_name(coordinator.address),
            manufacturer="Outdoorchef",
            model="Easy Check",
        )

    @property
    def native_value(self) -> float | None:
        """Last received value."""
        reading = self.coordinator.reading
        return None if reading is None else self.entity_description.value_fn(reading)


class StationEntity(CoordinatorEntity[StationCoordinator], SensorEntity):
    """Common part of all sensors on the station's device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: StationCoordinator, key: str) -> None:
        """Attach the sensor to the station's device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            name=station_name(coordinator.address),
            manufacturer="Outdoorchef",
            model="Easy Check Station",
        )


class StationSensor(StationEntity):
    """Battery of the station."""

    def __init__(
        self, coordinator: StationCoordinator, description: SensorEntityDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Available while the station is connected."""
        return self.coordinator.voltage is not None

    @property
    def native_value(self) -> float | None:
        """Voltage or the level derived from it."""
        voltage = self.coordinator.voltage
        if voltage is None or self.entity_description is STATION_VOLTAGE:
            return voltage
        return station_battery(voltage)


class ChannelSensor(StationEntity):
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

"""Sensors per probe: core temperature, ambient temperature, battery."""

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
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import probe_name
from .coordinator import EasyCheckConfigEntry, EasyCheckCoordinator
from .parser import Reading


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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EasyCheckConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors of one probe."""
    async_add_entities(EasyCheckSensor(entry.runtime_data, d) for d in SENSORS)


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

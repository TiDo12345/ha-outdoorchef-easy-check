"""Shows whether Home Assistant is connected to the station right now."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EasyCheckCoordinator
from .entity import StationEntity
from .station import StationCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensor for the station."""
    if isinstance(entry.runtime_data, StationCoordinator):
        async_add_entities([ConnectedSensor(entry.runtime_data)])


class ConnectedSensor(StationEntity, BinarySensorEntity):
    """On while the station relays the probes."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "connected"

    def __init__(self, coordinator: StationCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "connected")

    @property
    def is_on(self) -> bool:
        """Whether the connection exists."""
        return self.coordinator.connected

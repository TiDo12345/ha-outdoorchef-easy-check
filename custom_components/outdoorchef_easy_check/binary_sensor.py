"""Shows whether the station is connected and which probes are in use."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CHANNELS
from .coordinator import EasyCheckCoordinator
from .entity import ChannelEntity, StationEntity
from .station import StationCoordinator

# Nothing is requested from the devices.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors for the station."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, StationCoordinator):
        async_add_entities([ConnectedSensor(coordinator)])
        async_add_entities(InUseSensor(coordinator, c) for c in CHANNELS)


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


class InUseSensor(ChannelEntity, BinarySensorEntity):
    """On while the probe is outside the charger."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: StationCoordinator, channel: int) -> None:
        """Initialize."""
        super().__init__(coordinator, channel, "in_use")

    @property
    def available(self) -> bool:
        """Keep the last known state while the station is nearby."""
        return (
            self.coordinator.voltage is not None
            and self._channel in self.coordinator.in_use
        )

    @property
    def is_on(self) -> bool | None:
        """Whether the probe is in use."""
        return self.coordinator.in_use.get(self._channel)

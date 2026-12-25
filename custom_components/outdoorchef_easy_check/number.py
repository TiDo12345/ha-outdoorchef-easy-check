"""Target temperature of each station channel."""

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CHANNELS
from .coordinator import EasyCheckCoordinator
from .entity import ChannelEntity
from .station import StationCoordinator

# The station takes one command at a time.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the targets of the station."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, StationCoordinator):
        async_add_entities(TargetNumber(coordinator, c) for c in CHANNELS)


class TargetNumber(ChannelEntity, NumberEntity):
    """Target stored in the station, shared with the manufacturer's app."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1

    def __init__(self, coordinator: StationCoordinator, channel: int) -> None:
        """Initialize."""
        super().__init__(coordinator, channel, "target_temperature")

    @property
    def available(self) -> bool:
        """Available once the station has reported its targets."""
        return self._channel in self.coordinator.targets

    @property
    def native_value(self) -> float:
        """Target; 0 means none."""
        return self.coordinator.targets.get(self._channel) or 0

    async def async_set_native_value(self, value: float) -> None:
        """Store the target in the station; 0 removes it."""
        # Converted from °F, "none" may arrive as a tiny value instead of 0.
        await self.coordinator.async_set_target(self._channel, round(value, 1) or None)

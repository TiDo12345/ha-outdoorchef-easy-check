"""Common part of all entities on the station's device."""

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import station_name
from .station import StationCoordinator


class StationEntity(CoordinatorEntity[StationCoordinator]):
    """Entity on the station's device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: StationCoordinator, key: str) -> None:
        """Attach the entity to the station's device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            name=station_name(coordinator.address),
            manufacturer="Outdoorchef",
            model="Easy Check Station",
        )

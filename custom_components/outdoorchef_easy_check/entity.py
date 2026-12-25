"""Common part of all entities on the station's device."""

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import station_name
from .station import StationCoordinator


def station_device_info(address: str) -> DeviceInfo:
    """Describe the station's device."""
    return DeviceInfo(
        connections={(CONNECTION_BLUETOOTH, address)},
        name=station_name(address),
        manufacturer="Outdoorchef",
        model="Easy Check Station",
    )


class StationEntity(CoordinatorEntity[StationCoordinator]):
    """Entity on the station's device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: StationCoordinator, key: str) -> None:
        """Attach the entity to the station's device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_device_info = station_device_info(coordinator.address)

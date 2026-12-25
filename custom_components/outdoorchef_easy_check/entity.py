"""Common part of all entities on the station's device."""

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, station_name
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


class ChannelEntity(StationEntity):
    """Entity of one channel, named after the assigned probe."""

    def __init__(self, coordinator: StationCoordinator, channel: int, key: str) -> None:
        """Choose the name."""
        super().__init__(coordinator, f"{channel}_{key}")
        self._channel = channel
        address = coordinator.probes.get(channel)
        entries = coordinator.hass.config_entries
        probe = address and entries.async_entry_for_domain_unique_id(DOMAIN, address)
        if probe:
            self._attr_translation_key = key
            self._attr_translation_placeholders = {"probe": probe.title}
        else:
            self._attr_translation_key = f"channel_{key}"
            self._attr_translation_placeholders = {"channel": str(channel)}

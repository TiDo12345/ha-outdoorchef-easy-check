"""Diagnostics to attach to a bug report, without any Bluetooth address."""

from typing import Any

from homeassistant.components.bluetooth import (
    async_discovered_service_info,
    async_last_service_info,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, SERVICE_DATA_UUID, STATION_NAME_PREFIX
from .coordinator import EasyCheckCoordinator
from .station import StationCoordinator


def _hex(hass: HomeAssistant, data: bytes) -> str:
    """Raw data as text, with the addresses of all known devices set to zero."""
    known = {entry.unique_id for entry in hass.config_entries.async_entries(DOMAIN)}
    known |= {
        info.address
        for info in async_discovered_service_info(hass, connectable=False)
        if SERVICE_DATA_UUID in info.service_data
        or info.name.startswith(STATION_NAME_PREFIX)
    }
    for text in known:
        address = bytes.fromhex(text.replace(":", ""))
        data = data.replace(address, bytes(6)).replace(address[::-1], bytes(6))
    return data.hex()


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator]
) -> dict[str, Any]:
    """Return what was received, and what was read from it."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, StationCoordinator):
        info = async_last_service_info(hass, coordinator.address, connectable=True)
        return {
            "type": "station",
            # Without a name, Home Assistant puts the address here.
            "name": info.name
            if info and info.name.startswith(STATION_NAME_PREFIX)
            else None,
            "rssi": info and info.rssi,
            "connection": coordinator.connection,
            "assigned_channels": sorted(coordinator.probes),
            "voltage": coordinator.voltage,
            "readings": {c: repr(r) for c, r in coordinator.readings.items()},
            "targets": dict(coordinator.targets),
            "last_notifications": [
                _hex(hass, data) for data in coordinator.frames.values()
            ],
        }
    info = async_last_service_info(hass, coordinator.address, connectable=False)
    data = info.service_data.get(SERVICE_DATA_UUID) if info else None
    return {
        "type": "probe",
        "rssi": info and info.rssi,
        "available": coordinator.available,
        "reading": repr(coordinator.reading),
        "service_data": data and _hex(hass, data),
    }

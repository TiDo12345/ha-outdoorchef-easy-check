"""Diagnostics to attach to a bug report, without any Bluetooth address."""

from typing import Any

from homeassistant.components.bluetooth import async_last_service_info
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant

from .const import DOMAIN, SERVICE_DATA_UUID
from .coordinator import EasyCheckCoordinator
from .station import StationCoordinator


def _hex(hass: HomeAssistant, data: bytes) -> str:
    """Raw data as text, with the addresses of all own devices set to zero."""
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False):
        address = bytes.fromhex(entry.data[CONF_ADDRESS].replace(":", ""))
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
            "name": info and info.name,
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

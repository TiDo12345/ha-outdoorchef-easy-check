"""Outdoorchef Easy Check: wireless meat probes and their station over Bluetooth."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_STATION, DOMAIN
from .coordinator import EasyCheckCoordinator
from .station import StationCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator]
) -> bool:
    """Set up one probe or the station."""
    coordinator: EasyCheckCoordinator | StationCoordinator
    if entry.data.get(CONF_STATION):
        coordinator = StationCoordinator(hass, entry)
    else:
        coordinator = EasyCheckCoordinator(hass, entry.data[CONF_ADDRESS])
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(coordinator.async_start())
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator]
) -> bool:
    """Unload one probe or the station."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    if isinstance(entry.runtime_data, StationCoordinator):
        await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Free the station channel of a removed probe; it then gets its own sensors."""
    address = entry.data.get(CONF_ADDRESS)
    for station in hass.config_entries.async_entries(DOMAIN):
        options = {k: v for k, v in station.options.items() if v != address}
        if options != station.options:
            hass.config_entries.async_update_entry(station, options=options)
            hass.config_entries.async_schedule_reload(station.entry_id)

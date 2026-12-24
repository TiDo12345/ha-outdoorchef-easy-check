"""Outdoorchef Easy Check: wireless meat probes and their station over Bluetooth."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_STATION
from .coordinator import EasyCheckCoordinator
from .station import StationCoordinator

PLATFORMS = [Platform.NUMBER, Platform.SELECT, Platform.SENSOR]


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
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

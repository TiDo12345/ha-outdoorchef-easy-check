"""Outdoorchef Easy Check: wireless meat probes over Bluetooth, listen-only."""

from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .coordinator import EasyCheckConfigEntry, EasyCheckCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: EasyCheckConfigEntry) -> bool:
    """Set up one probe."""
    coordinator = EasyCheckCoordinator(hass, entry.data[CONF_ADDRESS])
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(coordinator.async_start())
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EasyCheckConfigEntry) -> bool:
    """Unload one probe."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

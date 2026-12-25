"""Choose when Home Assistant connects to the station."""

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONNECTIONS
from .coordinator import EasyCheckCoordinator
from .entity import StationEntity
from .station import StationCoordinator

# The choice is only stored, the station gets no command.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[EasyCheckCoordinator | StationCoordinator],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the selection for the station."""
    if isinstance(entry.runtime_data, StationCoordinator):
        async_add_entities([ConnectionSelect(entry.runtime_data)])


class ConnectionSelect(StationEntity, SelectEntity):
    """Automatic, always or off."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = CONNECTIONS
    _attr_translation_key = "connection"

    def __init__(self, coordinator: StationCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "connection")

    @property
    def current_option(self) -> str:
        """Current choice."""
        return self.coordinator.connection

    async def async_select_option(self, option: str) -> None:
        """Change it."""
        self.coordinator.async_set_connection(option)

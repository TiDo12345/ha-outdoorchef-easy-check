"""Discovery, setup and unload inside Home Assistant."""

from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from bleak.backends.device import BLEDevice
from habluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.outdoorchef_easy_check.const import DOMAIN, SERVICE_DATA_UUID

ADDRESS = "AA:BB:CC:DD:EE:FF"
PACKET = bytes.fromhex("100c03e1cc02aa648403ffeeddccbbaa")


@pytest.fixture(autouse=True)
def _setup(enable_custom_integrations: None, enable_bluetooth: None) -> None:
    """Load this integration and a fake Bluetooth adapter."""


def service_info(data: bytes = PACKET) -> BluetoothServiceInfoBleak:
    """Build an advertisement."""
    return BluetoothServiceInfoBleak(
        name=ADDRESS,
        address=ADDRESS,
        rssi=-60,
        manufacturer_data={},
        service_data={SERVICE_DATA_UUID: data},
        service_uuids=[],
        source="local",
        device=BLEDevice(ADDRESS, None, {}),
        advertisement=None,
        connectable=False,
        time=0,
        tx_power=None,
    )


async def test_discovery_setup_unload(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info()
    )
    assert result["type"] is FlowResultType.FORM
    with (
        patch(
            "custom_components.outdoorchef_easy_check.coordinator.async_last_service_info",
            return_value=service_info(),
        ),
        patch(
            "homeassistant.components.bluetooth.update_coordinator.async_address_present",
            return_value=True,
        ),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Easy Check EEFF"

    registry = er.async_get(hass)
    values = {}
    for key in ("core_temperature", "ambient_temperature", "battery"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{ADDRESS}_{key}")
        values[key] = float(hass.states.get(entity_id).state)
    assert values == {
        "core_temperature": 71.6,
        "ambient_temperature": 90.0,
        "battery": 100,
    }

    entry = result["result"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_foreign_device(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info(b"\x01")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_supported"


async def test_manual(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["reason"] == "discovery_only"

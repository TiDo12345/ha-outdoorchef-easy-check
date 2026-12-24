"""Discovery, setup and unload inside Home Assistant."""

import asyncio
from datetime import timedelta
from time import monotonic
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from bleak.backends.device import BLEDevice
from habluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.outdoorchef_easy_check import station as station_module
from custom_components.outdoorchef_easy_check.const import DOMAIN, SERVICE_DATA_UUID

ADDRESS = "AA:BB:CC:DD:EE:FF"
STATION = "11:22:33:44:55:66"
PACKET = bytes.fromhex("100c03e1cc02aa648403ffeeddccbbaa")


@pytest.fixture(autouse=True)
def _setup(enable_custom_integrations: None, enable_bluetooth: None) -> None:
    """Load this integration and a fake Bluetooth adapter."""


def service_info(
    data: bytes = PACKET, age: float = 0
) -> BluetoothServiceInfoBleak:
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
        time=monotonic() - age,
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


def station_info() -> BluetoothServiceInfoBleak:
    """Build an advertisement of the station."""
    return BluetoothServiceInfoBleak(
        name="FM2301+",
        address=STATION,
        rssi=-60,
        manufacturer_data={36606: b"\x66\x55\x44\x33\x22\x11"},
        service_data={},
        service_uuids=[],
        source="local",
        device=BLEDevice(STATION, "FM2301+", {}),
        advertisement=None,
        connectable=True,
        time=monotonic(),
        tx_power=None,
    )


def state(hass: HomeAssistant, unique_id: str) -> str:
    """State of the sensor with this unique ID."""
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    return hass.states.get(entity_id).state


STATUS = "0005940f00016400000000ffff00006400000000ffff00006400000000ffff00006400000000ffff00"


def fake_station(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[AsyncMock, AsyncMock, asyncio.Event]:
    """Replace the Bluetooth connection to the station."""
    client = AsyncMock()
    connect = AsyncMock(return_value=client)
    subscribed = asyncio.Event()
    client.start_notify.side_effect = lambda *_: subscribed.set()
    monkeypatch.setattr(station_module, "establish_connection", connect)
    monkeypatch.setattr(
        station_module,
        "async_ble_device_from_address",
        lambda *_: BLEDevice(STATION, "FM2301+", {}),
    )
    monkeypatch.setattr(
        station_module, "async_last_service_info", lambda *_, **__: station_info()
    )
    return client, connect, subscribed


async def test_station(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    """Channel 1 feeds the assigned probe, channel 2 its own sensors."""
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    assert await hass.config_entries.async_setup(probe.entry_id)
    await hass.async_block_till_done()
    assert state(hass, f"{ADDRESS}_core_temperature") == "unavailable"

    client, connect, subscribed = fake_station(monkeypatch)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=station_info()
    )
    assert result["step_id"] == "station"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"channel_1": ADDRESS, "channel_2": ADDRESS}
    )
    assert result["errors"] == {"base": "duplicate_probe"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"channel_1": ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Easy Check Station 5566"
    entry = result["result"]
    async with asyncio.timeout(5):
        await subscribed.wait()

    notify = client.start_notify.call_args.args[1]
    for frame in ("00000164cc028403c9", "00000232d700d200d5", "0001980f01010101"):
        notify(None, bytearray.fromhex(frame))
    await hass.async_block_till_done()
    assert state(hass, f"{ADDRESS}_core_temperature") == "71.6"
    assert state(hass, f"{STATION}_2_core_temperature") == "21.5"
    assert state(hass, f"{STATION}_2_ambient_temperature") == "21.0"
    assert state(hass, f"{STATION}_2_battery") == "50"
    assert state(hass, f"{STATION}_3_battery") == "unavailable"
    assert state(hass, f"{STATION}_battery") == "100"
    assert float(state(hass, f"{STATION}_voltage")) == 3.992
    registry = er.async_get(hass)
    assert not registry.async_get_entity_id("sensor", DOMAIN, f"{STATION}_1_battery")

    # A probe the station no longer receives becomes unavailable.
    coordinator = entry.runtime_data
    coordinator._channel_seen[2] -= station_module.CHANNEL_TIMEOUT + 1
    notify(None, bytearray.fromhex("0001980f01010101"))
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_2_battery") == "unavailable"
    assert state(hass, f"{ADDRESS}_core_temperature") == "71.6"

    # Losing the connection clears the readings, but not the station's battery.
    connect.call_args.kwargs["disconnected_callback"](client)
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_battery") == "100"
    assert state(hass, f"{ADDRESS}_core_temperature") == "unavailable"

    # Changing the assignment reloads the station.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"channel_2": ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.probes == {2: ADDRESS}
    assert not registry.async_get_entity_id("sensor", DOMAIN, f"{STATION}_2_battery")
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{STATION}_1_battery")

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_silent_probe(hass: HomeAssistant) -> None:
    """A silent probe becomes unavailable and comes back with the same packet."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    entry.add_to_hass(hass)
    key = f"{ADDRESS}_core_temperature"
    with patch(
        "custom_components.outdoorchef_easy_check.coordinator.async_last_service_info",
        return_value=service_info(),
    ) as last_info:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert state(hass, key) == "71.6"
        now = dt_util.utcnow()
        for step, (age, expected) in enumerate(
            ((60, "71.6"), (130, "unavailable"), (1, "71.6")), start=1
        ):
            last_info.return_value = service_info(age=age)
            async_fire_time_changed(hass, now + timedelta(seconds=31 * step))
            await hass.async_block_till_done()
            assert state(hass, key) == expected
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_target_and_connection(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Set a target, release the station for the app, switch the connection off."""
    monkeypatch.setattr(station_module, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(station_module, "RELEASE_SECONDS", 0)
    client, connect, subscribed = fake_station(monkeypatch)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=STATION,
        title="Station",
        data={"address": STATION, "station": True},
        options={"channel_1": ADDRESS},
    )
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    assert await hass.config_entries.async_setup(probe.entry_id)
    await hass.async_block_till_done()
    entry.add_to_hass(hass)
    if entry.state is ConfigEntryState.NOT_LOADED:
        assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        await subscribed.wait()
    notify = client.start_notify.call_args.args[1]
    notify(None, bytearray.fromhex(STATUS))
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    number = registry.async_get_entity_id(
        "number", DOMAIN, f"{STATION}_1_target_temperature"
    )
    select = registry.async_get_entity_id("select", DOMAIN, f"{STATION}_connection")
    assert float(hass.states.get(number).state) == 0
    assert hass.states.get(select).state == "auto"

    monkeypatch.setattr(station_module, "CONFIRM_TIMEOUT", 0.05)
    attempts = 0

    async def confirm(*_: object, **__: object) -> None:
        nonlocal attempts
        attempts += 1
        if attempts > 1:  # The first command gets lost.
            notify(None, bytearray.fromhex("ff00000000"))

    client.write_gatt_char.side_effect = confirm
    for value, command in ((60, "0103015802"), (0, "020301")):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": number, "value": value}, blocking=True
        )
        assert client.write_gatt_char.call_args.args[1].hex() == command
        assert float(hass.states.get(number).state) == value

    # The probe is not received directly, so the station stays connected.
    await asyncio.sleep(0.05)
    assert client.disconnect.await_count == 0

    # Once it is received directly, the station is released and left alone.
    monkeypatch.setattr(
        type(probe.runtime_data), "received_directly", lambda *_: True
    )
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            await asyncio.sleep(0.01)
    connections = connect.await_count
    await asyncio.sleep(0.05)
    assert connect.await_count == connections
    assert state(hass, f"{STATION}_battery") == "100"

    # Out of direct range again: connect. Switched off: disconnect at once.
    monkeypatch.setattr(
        type(probe.runtime_data), "received_directly", lambda *_: False
    )
    async with asyncio.timeout(5):
        while connect.await_count == connections:
            await asyncio.sleep(0.01)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": select, "option": "off"}, blocking=True
    )
    async with asyncio.timeout(5):
        while client.disconnect.await_count < 2:
            await asyncio.sleep(0.01)
    assert entry.options == {"channel_1": ADDRESS, "connection": "off"}
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": number, "value": 50}, blocking=True
        )
    assert await hass.config_entries.async_unload(entry.entry_id)

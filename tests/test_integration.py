"""Discovery, setup and unload inside Home Assistant."""

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from time import monotonic
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("homeassistant")

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from habluetooth import BluetoothServiceInfoBleak

from custom_components.outdoorchef_easy_check import station as station_module
from custom_components.outdoorchef_easy_check.const import DOMAIN, SERVICE_DATA_UUID
from custom_components.outdoorchef_easy_check.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.outdoorchef_easy_check.parser import Reading
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

try:
    from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
except ImportError:  # Home Assistant 2026.10
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )

ADDRESS = "AA:BB:CC:DD:EE:FF"
STATION = "11:22:33:44:55:66"
PACKET = bytes.fromhex("100c03e1cc02aa648403ffeeddccbbaa")


@pytest.fixture(autouse=True)
def _setup(enable_custom_integrations: None, enable_bluetooth: None) -> None:
    """Load this integration and a fake Bluetooth adapter."""


@pytest.fixture
def entity_registry_enabled_by_default() -> Iterator[None]:
    """Also create the entities that are disabled by default."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default",
        return_value=True,
    ):
        yield


def service_info(data: bytes = PACKET, age: float = 0) -> BluetoothServiceInfoBleak:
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


def state(hass: HomeAssistant, unique_id: str, platform: str = "sensor") -> str:
    """State of the entity with this unique ID."""
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    return hass.states.get(entity_id).state


STATUS = (
    "0005940f00016400000000ffff00006400000000ffff00006400000000ffff00006400000000ffff00"
)


def fake_station(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[AsyncMock, AsyncMock, asyncio.Event]:
    """Replace the Bluetooth connection to the station."""
    client = AsyncMock()
    client.read_gatt_char.return_value = bytearray(b"V0.1.1\0")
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


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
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
    assert state(hass, f"{STATION}_connected", "binary_sensor") == "on"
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
    # A notification that arrives while disconnecting must not bring them back.
    client.disconnect.side_effect = lambda: notify(
        None, bytearray.fromhex("00000164cc028403c9")
    )
    connect.call_args.kwargs["disconnected_callback"](client)
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_battery") == "100"
    assert state(hass, f"{STATION}_connected", "binary_sensor") == "off"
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
    monkeypatch.setattr(type(probe.runtime_data), "received_directly", lambda *_: True)
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            await asyncio.sleep(0.01)
    connections = connect.await_count
    await asyncio.sleep(0.05)
    assert connect.await_count == connections
    assert state(hass, f"{STATION}_battery") == "100"
    assert state(hass, f"{STATION}_connected", "binary_sensor") == "off"

    # Out of direct range again: connect. Switched off: disconnect at once.
    monkeypatch.setattr(type(probe.runtime_data), "received_directly", lambda *_: False)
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


def add_station(hass: HomeAssistant, options: dict[str, str]) -> MockConfigEntry:
    """Add the station to Home Assistant without setting it up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=STATION,
        title="Station",
        data={"address": STATION, "station": True},
        options=options,
    )
    entry.add_to_hass(hass)
    return entry


async def test_unexpected_error_and_failing_disconnect(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep trying after any error, but stop for good when unloaded."""
    monkeypatch.setattr(station_module, "MAX_RECONNECT_SECONDS", 0.01)
    client, connect, subscribed = fake_station(monkeypatch)
    connect.side_effect = [RuntimeError("unexpected"), BleakError("weak"), client]
    client.disconnect.side_effect = BleakError("already gone")
    entry = add_station(hass, {"connection": "always"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        await subscribed.wait()
    assert connect.await_count == 3
    task = entry.runtime_data._task
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert task.done()
    assert client.disconnect.await_count == 1


async def test_retry_takes_longer(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wait longer after each failure, and start over once data arrives."""
    coordinator = station_module.StationCoordinator(hass, add_station(hass, {}))
    assert [coordinator._retry_seconds() for _ in range(5)] == [15, 30, 60, 120, 120]
    coordinator.async_handle_data(bytes.fromhex("0001980f01010101"))
    assert coordinator._retry_seconds() == 15


async def test_command_without_status(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command is sent even if the status after connecting got lost."""
    monkeypatch.setattr(station_module, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(station_module, "STATUS_SECONDS", 0)
    client, _, subscribed = fake_station(monkeypatch)
    entry = add_station(hass, {"connection": "always"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        await subscribed.wait()
    notify = client.start_notify.call_args.args[1]
    client.write_gatt_char.side_effect = lambda *_, **__: notify(
        None, bytearray.fromhex("ff00000000")
    )
    async with asyncio.timeout(5):
        await entry.runtime_data.async_set_target(2, 55)
    assert entry.runtime_data.targets == {2: 55}
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_removed_probe_frees_channel(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Removing a probe gives its channel own sensors again."""
    fake_station(monkeypatch)
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    assert await hass.config_entries.async_setup(probe.entry_id)
    await hass.async_block_till_done()
    entry = add_station(hass, {"channel_1": ADDRESS, "connection": "off"})
    if entry.state is ConfigEntryState.NOT_LOADED:
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    key = f"{STATION}_1_battery"
    registry = er.async_get(hass)
    assert not registry.async_get_entity_id("sensor", DOMAIN, key)

    await hass.config_entries.async_remove(probe.entry_id)
    await hass.async_block_till_done()
    assert entry.options == {"connection": "off"}
    assert registry.async_get_entity_id("sensor", DOMAIN, key)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Diagnostics show the raw data, but no address."""
    client, _, subscribed = fake_station(monkeypatch)
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    assert await hass.config_entries.async_setup(probe.entry_id)
    await hass.async_block_till_done()
    entry = add_station(hass, {"channel_1": ADDRESS, "connection": "always"})
    if entry.state is ConfigEntryState.NOT_LOADED:
        assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        await subscribed.wait()
    notify = client.start_notify.call_args.args[1]
    for frame in ("0009ffeeddccbbaa", "0009112233445566", STATUS):
        notify(None, bytearray.fromhex(frame))

    path = (
        "custom_components.outdoorchef_easy_check.diagnostics.async_last_service_info"
    )
    with patch(path, return_value=station_info()):
        result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["last_notifications"] == ["0009000000000000", STATUS]
    assert result["assigned_channels"] == [1]
    assert "5566" not in str(result)
    with patch(path, return_value=service_info()):
        result = await async_get_config_entry_diagnostics(hass, probe)
    assert result["service_data"] == "100c03e1cc02aa648403000000000000"
    with patch(path, return_value=None):
        result = await async_get_config_entry_diagnostics(hass, probe)
    assert result["service_data"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_station_goes_silent(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reading from the station expires even if nobody clears it."""
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    assert await hass.config_entries.async_setup(probe.entry_id)
    await hass.async_block_till_done()
    key = f"{ADDRESS}_core_temperature"
    probe.runtime_data.async_handle_station_reading(Reading(71.6, 90.0, 100))
    await hass.async_block_till_done()
    assert state(hass, key) == "71.6"
    probe.runtime_data._station_seen -= 121
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert state(hass, key) == "unavailable"
    assert await hass.config_entries.async_unload(probe.entry_id)


async def test_late_confirmation(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The late confirmation of one command does not confirm the next one."""
    monkeypatch.setattr(station_module, "CONFIRM_TIMEOUT", 0.1)
    monkeypatch.setattr(station_module, "COMMAND_TIMEOUT", 2)
    client, _, subscribed = fake_station(monkeypatch)
    entry = add_station(hass, {"connection": "always"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        await subscribed.wait()
    coordinator = entry.runtime_data
    notify = client.start_notify.call_args.args[1]
    notify(None, bytearray.fromhex(STATUS))

    def confirm() -> None:
        notify(None, bytearray.fromhex("ff00000000"))

    sent = []

    async def write(_: str, command: bytes, **__: object) -> None:
        sent.append(command)
        if len(sent) == 2:
            confirm()  # For the first attempt; the second one is confirmed later.
            hass.loop.call_later(0.05, confirm)

    client.write_gatt_char.side_effect = write
    first = hass.async_create_task(coordinator.async_set_target(1, 60))
    second = hass.async_create_task(coordinator.async_set_target(2, 70))
    async with asyncio.timeout(5):
        await first
        with pytest.raises(HomeAssistantError):
            await second
    assert coordinator.targets[1] == 60
    assert coordinator.targets[2] is None

    # After the failure, the targets are read again with a new connection.
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            await asyncio.sleep(0.01)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_frozen_readings(hass: HomeAssistant) -> None:
    """Neither an unknown packet nor an old station reading is shown as current."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    entry.add_to_hass(hass)
    key = f"{ADDRESS}_core_temperature"
    now = dt_util.utcnow()
    with patch(
        "custom_components.outdoorchef_easy_check.coordinator.async_last_service_info",
        return_value=service_info(age=10),
    ) as last_info:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert state(hass, key) == "71.6"
        entry.runtime_data.async_handle_station_reading(Reading(80.0, 90.0, 100))
        entry.runtime_data.async_handle_station_reading(None)
        async_fire_time_changed(hass, now + timedelta(seconds=31))
        await hass.async_block_till_done()
        assert state(hass, key) == "80.0"  # Newer than the last direct packet.
        last_info.return_value = service_info()
        async_fire_time_changed(hass, now + timedelta(seconds=62))
        await hass.async_block_till_done()
        assert state(hass, key) == "71.6"
        last_info.return_value = service_info(b"\x01")
        async_fire_time_changed(hass, now + timedelta(seconds=93))
        await hass.async_block_till_done()
        assert state(hass, key) == "unavailable"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics_of_unknown_probe(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The address of a probe that was not added is hidden as well."""
    fake_station(monkeypatch)
    entry = add_station(hass, {"connection": "off"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data.async_handle_data(bytes.fromhex("0009ffeeddccbbaa"))
    path = "custom_components.outdoorchef_easy_check.diagnostics."
    with (
        patch(path + "async_discovered_service_info", return_value=[service_info()]),
        patch(path + "async_last_service_info", return_value=service_info()),
    ):
        result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["last_notifications"] == ["0009000000000000"]
    assert result["name"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_probe_without_station(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without the station, a probe has its sensors and nothing connects."""
    _, connect, _ = fake_station(monkeypatch)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        title="Easy Check EEFF",
        data={"address": ADDRESS},
    )
    entry.add_to_hass(hass)
    module = "custom_components.outdoorchef_easy_check."
    with (
        patch(
            module + "coordinator.async_last_service_info", return_value=service_info()
        ),
        patch(
            module + "diagnostics.async_last_service_info", return_value=service_info()
        ),
        patch(module + "sensor.async_last_service_info", return_value=service_info()),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        # These IDs are used in the README.
        assert {entity.entity_id for entity in entities} == {
            "sensor.easy_check_eeff_core_temperature",
            "sensor.easy_check_eeff_ambient_temperature",
            "sensor.easy_check_eeff_battery",
            "sensor.easy_check_eeff_signal_strength",
            "sensor.easy_check_eeff_last_seen",
        }
        for entity in entities:
            assert hass.states.get(entity.entity_id).state != "unavailable"
        result = await async_get_config_entry_diagnostics(hass, entry)
        assert result["available"]
        assert result["service_data"].endswith("000000000000")
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert state(hass, f"{ADDRESS}_core_temperature") == "71.6"
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    assert connect.await_count == 0
    assert not [r for r in caplog.records if r.levelname in ("ERROR", "CRITICAL")]


async def test_station_entity_ids(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The entity IDs of the station used in the README exist."""
    fake_station(monkeypatch)
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        title="Easy Check EEFF",
        data={"address": ADDRESS},
    ).add_to_hass(hass)
    entry = add_station(hass, {"channel_1": ADDRESS, "connection": "off"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for entity_id in (
        "number.easy_check_station_5566_easy_check_eeff_target_temperature",
        "binary_sensor.easy_check_station_5566_connected",
        "select.easy_check_station_5566_connection",
    ):
        assert hass.states.get(entity_id) is not None, entity_id
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_connection_breaks_off_right_away(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A connection that is lost while subscribing never counts as connected."""
    client, connect, _ = fake_station(monkeypatch)
    client.start_notify.side_effect = lambda *_: connect.call_args.kwargs[
        "disconnected_callback"
    ](client)
    entry = add_station(hass, {"connection": "always"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    states = []
    coordinator.async_add_listener(lambda: states.append(coordinator.connected))
    client.disconnect.reset_mock()
    connect.reset_mock()
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            coordinator._wake.set()
            await asyncio.sleep(0.01)
    assert states
    assert not any(states)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_signal_strength(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Updated regularly, unavailable without packets, kept while connected."""
    fake_station(monkeypatch)
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    station = add_station(hass, {"connection": "off"})
    now = dt_util.utcnow()
    step = 0

    async def signals() -> tuple[str, str]:
        nonlocal step
        step += 1
        async_fire_time_changed(hass, now + timedelta(seconds=31 * step))
        await hass.async_block_till_done()
        return (
            state(hass, f"{ADDRESS}_signal_strength"),
            state(hass, f"{STATION}_signal_strength"),
        )

    with patch(
        "custom_components.outdoorchef_easy_check.sensor.async_last_service_info",
        return_value=service_info(),
    ) as last_info:
        assert await hass.config_entries.async_setup(probe.entry_id)
        await hass.async_block_till_done()
        if station.state is ConfigEntryState.NOT_LOADED:
            assert await hass.config_entries.async_setup(station.entry_id)
            await hass.async_block_till_done()
        assert await signals() == ("-60", "-60")
        station.runtime_data.connected = True
        last_info.return_value = service_info(age=130)
        assert await signals() == ("unavailable", "-60")
        station.runtime_data.connected = False
        assert await signals() == ("unavailable", "unavailable")
        last_info.return_value = service_info()
        assert await signals() == ("-60", "-60")
    assert await hass.config_entries.async_unload(probe.entry_id)
    assert await hass.config_entries.async_unload(station.entry_id)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_station_diagnostic_entities(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Signal at the station, probes in use and the station's version."""
    client, connect, subscribed = fake_station(monkeypatch)
    entry = add_station(hass, {"connection": "auto"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        await subscribed.wait()
        while client.read_gatt_char.await_count < 2:
            await asyncio.sleep(0)
    await hass.async_block_till_done()
    [device] = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.name == "Easy Check Station 5566"
    assert (device.sw_version, device.hw_version) == ("V0.1.1", "V0.1.1")

    notify = client.start_notify.call_args.args[1]
    signal = f"{STATION}_1_station_signal"
    assert state(hass, signal) == "unavailable"
    for frame, expected in (
        ("00000164cc028403c9", "-55"),
        ("00000164cc028403cc", "-55"),  # -52, too small a change
        ("00000164cc028403d5", "-43"),
    ):
        notify(None, bytearray.fromhex(frame))
        await hass.async_block_till_done()
        assert state(hass, signal) == expected

    notify(None, bytearray.fromhex("0001980f01000000"))
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_1_in_use", "binary_sensor") == "on"
    assert state(hass, f"{STATION}_2_in_use", "binary_sensor") == "off"

    # After the connection, only the state in use is kept.
    connect.call_args.kwargs["disconnected_callback"](client)
    async with asyncio.timeout(5):
        while client.disconnect.await_count == 0:
            await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert state(hass, signal) == "unavailable"
    assert state(hass, f"{STATION}_1_in_use", "binary_sensor") == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unreadable_version(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The station works without its version."""
    client, _, _ = fake_station(monkeypatch)
    client.read_gatt_char.side_effect = BleakError("weak")
    entry = add_station(hass, {"connection": "always"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    async with asyncio.timeout(5):
        while client.read_gatt_char.await_count == 0:
            await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_connected", "binary_sensor") == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_last_seen(hass: HomeAssistant) -> None:
    """Moves in steps while packets arrive, exact once the probe is silent."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    key = f"{ADDRESS}_last_seen"
    assert state(hass, key) == "unknown"
    coordinator = entry.runtime_data
    now = dt_util.utcnow()
    start = monotonic() - 100
    states = []
    for step, seen in enumerate((0, 30, 70, 90, 90), start=1):
        coordinator.last_data_at = start + seen
        async_fire_time_changed(hass, now + timedelta(seconds=31 * step))
        await hass.async_block_till_done()
        states.append(dt_util.parse_datetime(state(hass, key)))
    moved = [(s - states[0]).total_seconds() for s in states]
    assert moved == pytest.approx([0, 0, 70, 70, 90], abs=1)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_already_configured(hass: HomeAssistant) -> None:
    """The same probe cannot be added twice."""
    MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info()
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_recover_from_error(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe on two channels is refused; the connection mode is kept."""
    fake_station(monkeypatch)
    MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    ).add_to_hass(hass)
    entry = add_station(hass, {"connection": "off"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"channel_1": ADDRESS, "channel_2": ADDRESS}
    )
    assert result["errors"] == {"base": "duplicate_probe"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"channel_2": ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {"connection": "off", "channel_2": ADDRESS}
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_disabled_by_default(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rarely needed values are off for new installations."""
    fake_station(monkeypatch)
    entry = add_station(hass, {"connection": "off"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    disabled = {e.unique_id.removeprefix(STATION) for e in entities if e.disabled_by}
    assert disabled == {
        "_signal_strength",
        "_voltage",
        *(f"_{channel}_station_signal" for channel in range(1, 5)),
    }
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_log_once(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Log once when a device disappears and once when it is back."""
    caplog.set_level("INFO", logger="custom_components.outdoorchef_easy_check")
    fake_station(monkeypatch)
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    assert await hass.config_entries.async_setup(probe.entry_id)
    station = add_station(hass, {"connection": "off"})
    if station.state is ConfigEntryState.NOT_LOADED:
        assert await hass.config_entries.async_setup(station.entry_id)
    await hass.async_block_till_done()

    def logged(name: str) -> list[str]:
        return [
            r.getMessage().removeprefix(f"{name} is ")
            for r in caplog.records
            if r.getMessage().startswith(f"{name} is ")
        ]

    reading = Reading(71.6, 90.0, 100)
    for value in (reading, reading, None, None, reading):
        probe.runtime_data.async_handle_station_reading(value)
    assert logged("Easy Check EEFF") == [
        "available again",
        "unavailable",
        "available again",
    ]
    for voltage in (4.0, 3.9, None, None, 4.0):
        station.runtime_data._set_voltage(voltage)
    assert logged("Easy Check Station 5566") == ["unavailable", "available again"]
    assert await hass.config_entries.async_unload(probe.entry_id)
    assert await hass.config_entries.async_unload(station.entry_id)


async def test_station_disappears(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A station that is switched off becomes unavailable; only it has options."""
    fake_station(monkeypatch)
    probe = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="Probe", data={"address": ADDRESS}
    )
    probe.add_to_hass(hass)
    entry = add_station(hass, {"connection": "off"})
    assert entry.supports_options
    assert not probe.supports_options
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    coordinator.async_handle_data(bytes.fromhex("0001980f01000000"))
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_battery") == "100"
    assert state(hass, f"{STATION}_1_in_use", "binary_sensor") == "on"
    coordinator._disconnected_at = monotonic() - station_module.ABSENT_SECONDS - 1
    monkeypatch.setattr(
        station_module, "async_last_service_info", lambda *_, **__: None
    )
    assert not coordinator._wanted()
    await hass.async_block_till_done()
    assert state(hass, f"{STATION}_battery") == "unavailable"
    assert state(hass, f"{STATION}_1_in_use", "binary_sensor") == "unavailable"
    assert await hass.config_entries.async_unload(entry.entry_id)

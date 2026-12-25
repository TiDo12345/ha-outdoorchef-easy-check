"""Tests for the packet parser. Address and packets are made up."""

import importlib.util
from pathlib import Path
import sys

import pytest

# Loaded by path so that these tests run without Home Assistant.
_PATH = (
    Path(__file__).parents[1] / "custom_components/outdoorchef_easy_check/parser.py"
)
_SPEC = importlib.util.spec_from_file_location("easy_check_parser", _PATH)
parser = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = parser
_SPEC.loader.exec_module(parser)

ADDRESS = "AA:BB:CC:DD:EE:FF"


def packet(core: int = 716, battery: int = 100, ambient: int = 900) -> bytes:
    """Build a packet; temperatures in 0.1 °C."""
    return (
        bytes.fromhex("100c03e1")
        + core.to_bytes(2, "little", signed=True)
        + b"\xaa"
        + bytes([battery])
        + ambient.to_bytes(2, "little", signed=True)
        + bytes.fromhex("ffeeddccbbaa")
    )


def test_reading() -> None:
    assert parser.parse(ADDRESS, packet()) == parser.Reading(71.6, 90.0, 100)


def test_hot_ambient() -> None:
    assert parser.parse(ADDRESS, packet(ambient=7000)).ambient_temperature == 700.0


@pytest.mark.parametrize("core", [0x7FFF, -0x8000, 1501, -301])
def test_out_of_range_core_keeps_other_values(core: int) -> None:
    assert parser.parse(ADDRESS, packet(core=core)) == parser.Reading(None, 90.0, 100)


def test_invalid_battery() -> None:
    assert parser.parse(ADDRESS, packet(battery=255)).battery is None


@pytest.mark.parametrize("data", [None, b"", packet()[:-1], packet() + b"\x00"])
def test_wrong_length(data: bytes | None) -> None:
    assert parser.parse(ADDRESS, data) is None


def test_foreign_address() -> None:
    assert parser.parse("AA:BB:CC:DD:EE:00", packet()) is None
    assert parser.parse("not-an-address", packet()) is None


def test_station_probe_frame() -> None:
    update = parser.parse_station(bytes.fromhex("00000364cc028403c9"))
    assert update.readings == {3: parser.Reading(71.6, 90.0, 100)}
    assert update.signals == {3: -55}
    assert update.voltage is None


def test_station_battery_frame() -> None:
    update = parser.parse_station(bytes.fromhex("0001980f01010101"))
    assert update.voltage == 3.992
    assert update.readings == {}
    assert update.in_use == {1: True, 2: True, 3: True, 4: True}


def test_station_status_frame() -> None:
    update = parser.parse_station(
        bytes.fromhex(
            "0005940f00"
            "006600000000ffff00"
            "006400000000ffff00"
            "0164e500f000580200"
            "006500000000ffff00"
        )
    )
    assert update.voltage == 3.988
    assert update.readings == {}
    assert update.in_use == {1: False, 2: False, 3: True, 4: False}
    assert update.targets == {1: None, 2: None, 3: 60.0, 4: None}


def test_target_command() -> None:
    assert parser.target_command(3, 60.0).hex() == "0103035802"
    assert parser.target_command(3, None).hex() == "020303"


@pytest.mark.parametrize(
    "data", ["", "0000", "00000064cc028403c9", "00000564cc028403c9", "0005" + "00" * 38]
)
def test_station_other_frames(data: str) -> None:
    assert parser.parse_station(bytes.fromhex(data)) is None


@pytest.mark.parametrize(
    ("voltage", "level"), [(4.1, 100), (3.9, 100), (3.8, 74), (3.5, 49), (3.3, 0)]
)
def test_station_battery_level(voltage: float, level: int) -> None:
    assert parser.station_battery(voltage) == level

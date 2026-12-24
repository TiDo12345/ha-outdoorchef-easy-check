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

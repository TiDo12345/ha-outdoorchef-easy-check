"""Decodes the Bluetooth advertisements of Outdoorchef Easy Check probes.

The format is undocumented and was derived from received data.
Service data for UUID 0xAE65, 16 bytes:

  0-3   10 0c 03 e1   identical in all packets seen so far, meaning unknown
  4-5   core temperature in 0.1 °C, little endian
  6     aa            identical in all packets seen so far, meaning unknown
  7     battery in percent
  8-9   ambient temperature in 0.1 °C, little endian
  10-15 the probe's own Bluetooth address, reversed
"""

from dataclasses import dataclass

LENGTH = 16

# Anything outside is an error code or an unknown packet, not a reading.
# The manual states up to 100 °C for the core and 700 °C for the probe head.
CORE_RANGE = (-30.0, 150.0)
AMBIENT_RANGE = (-30.0, 750.0)


@dataclass(frozen=True, slots=True)
class Reading:
    """One decoded packet. None means there is no valid value."""

    core_temperature: float | None
    ambient_temperature: float | None
    battery: int | None


def _temperature(raw: bytes, valid: tuple[float, float]) -> float | None:
    value = int.from_bytes(raw, "little", signed=True) / 10
    return value if valid[0] <= value <= valid[1] else None


def parse(address: str, data: bytes | None) -> Reading | None:
    """Decode service data; None if the packet is not from a probe."""
    if data is None or len(data) != LENGTH:
        return None
    if data[:9:-1] != bytes.fromhex(address.replace(":", "")):
        return None
    return Reading(
        core_temperature=_temperature(data[4:6], CORE_RANGE),
        ambient_temperature=_temperature(data[8:10], AMBIENT_RANGE),
        battery=data[7] if data[7] <= 100 else None,
    )

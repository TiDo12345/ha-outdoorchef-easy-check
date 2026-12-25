"""Decodes the Bluetooth data of Outdoorchef Easy Check probes and their station.

The formats are undocumented and were derived from received data.

Probe: service data for UUID 0xAE65, 16 bytes:

  0-3   10 0c 03 e1   identical in all packets seen so far, meaning unknown
  4-5   core temperature in 0.1 °C, little endian
  6     aa            identical in all packets seen so far, meaning unknown
  7     battery in percent
  8-9   ambient temperature in 0.1 °C, little endian
  10-15 the probe's own Bluetooth address, reversed

Station: notifications of characteristic 0xFF01, numbers little endian:

  00 00  one probe, 9 bytes: channel, battery %, core, ambient, signal strength
  00 01  station, 8 bytes: battery in mV, one byte per channel (1 = probe in use,
         0 = in the charger)
  00 05  after connecting, 41 bytes: battery in mV, unknown byte, then 9 bytes per
         channel: in use, battery %, core, ambient, target (ffff = none), unknown byte

Commands to characteristic 0xFF02, each confirmed with ff 00 00 00 00:

  01 03  set a target: channel, temperature in 0.1 °C
  02 03  remove a target: channel
"""

from dataclasses import dataclass, field

LENGTH = 16
NO_TARGET = b"\xff\xff"
COMMAND_CONFIRMED = b"\xff\x00\x00\x00\x00"

# Anything outside is an error code or an unknown packet, not a reading.
# The manual states up to 100 °C for the core and 700 °C for the probe head.
CORE_RANGE = (-30.0, 150.0)
AMBIENT_RANGE = (-30.0, 750.0)

# Coarse steps, taken from the voltage limits in pyprobeplus.
STATION_BATTERY_STEPS = ((3.9, 100), (3.7, 74), (3.46, 49))


@dataclass(frozen=True, slots=True)
class Reading:
    """One decoded packet. None means there is no valid value."""

    core_temperature: float | None
    ambient_temperature: float | None
    battery: int | None


@dataclass(frozen=True, slots=True)
class StationUpdate:
    """One decoded notification of the station."""

    voltage: float | None = None
    readings: dict[int, Reading] = field(default_factory=dict)
    signals: dict[int, int] = field(default_factory=dict)
    in_use: dict[int, bool] = field(default_factory=dict)
    targets: dict[int, float | None] = field(default_factory=dict)


def _temperature(raw: bytes, valid: tuple[float, float]) -> float | None:
    value = int.from_bytes(raw, "little", signed=True) / 10
    return value if valid[0] <= value <= valid[1] else None


def parse(address: str, data: bytes | None) -> Reading | None:
    """Decode service data; None if the packet is not from a probe."""
    if data is None or len(data) != LENGTH:
        return None
    if data[:9:-1].hex() != address.replace(":", "").lower():
        return None
    return _reading(data[7], data[4:6], data[8:10])


def _reading(battery: int, core: bytes, ambient: bytes) -> Reading:
    return Reading(
        core_temperature=_temperature(core, CORE_RANGE),
        ambient_temperature=_temperature(ambient, AMBIENT_RANGE),
        battery=battery if battery <= 100 else None,
    )


def parse_station(data: bytes) -> StationUpdate | None:
    """Decode a notification of the station; None if it is of no interest."""
    if len(data) == 9 and data[:2] == b"\x00\x00" and 1 <= data[2] <= 4:
        signal = int.from_bytes(data[8:], signed=True)
        return StationUpdate(
            readings={data[2]: _reading(data[3], data[4:6], data[6:8])},
            signals={data[2]: signal} if signal < 0 else {},
        )
    if len(data) == 8 and data[:2] == b"\x00\x01":
        return StationUpdate(
            voltage=int.from_bytes(data[2:4], "little") / 1000,
            in_use={channel: data[3 + channel] == 1 for channel in range(1, 5)},
        )
    if len(data) == 41 and data[:2] == b"\x00\x05":
        blocks = {channel: data[9 * channel - 4 :] for channel in range(1, 5)}
        return StationUpdate(
            voltage=int.from_bytes(data[2:4], "little") / 1000,
            in_use={channel: block[0] == 1 for channel, block in blocks.items()},
            targets={
                channel: None
                if block[6:8] == NO_TARGET
                else int.from_bytes(block[6:8], "little") / 10
                for channel, block in blocks.items()
            },
        )
    return None


def target_command(channel: int, target: float | None) -> bytes:
    """Command that sets the target temperature of a channel, or removes it."""
    if target is None:
        return bytes((2, 3, channel))
    return bytes((1, 3, channel)) + round(target * 10).to_bytes(2, "little")


def station_battery(voltage: float) -> int:
    """Rough battery level of the station in percent."""
    return next(
        (level for limit, level in STATION_BATTERY_STEPS if voltage >= limit), 0
    )

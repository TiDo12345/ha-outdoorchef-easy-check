"""Constants for Outdoorchef Easy Check."""

DOMAIN = "outdoorchef_easy_check"
SERVICE_DATA_UUID = "0000ae65-0000-1000-8000-00805f9b34fb"

STATION_NAME_PREFIX = "FM2301"
STATION_NOTIFY_UUID = "0000ff01-0000-1000-8000-00805f9b34fb"
STATION_WRITE_UUID = "0000ff02-0000-1000-8000-00805f9b34fb"
STATION_SOFTWARE_UUID = "00002a28-0000-1000-8000-00805f9b34fb"
STATION_HARDWARE_UUID = "00002a27-0000-1000-8000-00805f9b34fb"
CONF_STATION = "station"
CONF_CONNECTION = "connection"
CONNECTION_AUTO = "auto"
CONNECTION_ALWAYS = "always"
CONNECTION_OFF = "off"
CONNECTIONS = [CONNECTION_AUTO, CONNECTION_ALWAYS, CONNECTION_OFF]
CHANNELS = (1, 2, 3, 4)


def channel_key(channel: int) -> str:
    """Option that holds the address of the probe on a station channel."""
    return f"channel_{channel}"


def probe_name(address: str) -> str:
    """Default name, made unique by the last four digits of the address."""
    return f"Easy Check {address[-5:].replace(':', '')}"


def station_name(address: str) -> str:
    """Default name of the charging station."""
    return f"Easy Check Station {address[-5:].replace(':', '')}"

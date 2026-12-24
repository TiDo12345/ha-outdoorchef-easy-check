"""Constants for Outdoorchef Easy Check."""

DOMAIN = "outdoorchef_easy_check"
SERVICE_DATA_UUID = "0000ae65-0000-1000-8000-00805f9b34fb"


def probe_name(address: str) -> str:
    """Default name, made unique by the last four digits of the address."""
    return f"Easy Check {address[-5:].replace(':', '')}"

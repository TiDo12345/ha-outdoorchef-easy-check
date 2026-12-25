# Outdoorchef Easy Check for Home Assistant

Unofficial Home Assistant integration for the wireless **Outdoorchef Easy Check** meat probes and
their charging station. It works locally over Bluetooth. No cloud, no app and no pairing needed.

> **Beta.** The data format is undocumented and was derived from the four probes of one Easy Check
> Quadro set. Temperatures below 0 °C and error codes are untested. Do not rely on it for food safety.

![Tile cards with core, ambient and target temperature of two probes](https://raw.githubusercontent.com/TiDo12345/ha-outdoorchef-easy-check/main/images/dashboard.png)

*Example dashboard with tile cards and sample values. The integration provides the entities, you add the cards.*

## Sensors per probe

| Sensor | Unit |
|---|---|
| Core temperature | °C (Home Assistant converts to °F if configured) |
| Ambient temperature | °C |
| Battery | % |

A probe becomes unavailable about two minutes after its last signal, for example in the charger.

## Charging station (optional)

The probes work without the station. If you add the station (`FM2301+`), Home Assistant connects to it
and receives all four probes through it. This helps when the station is closer to Home Assistant than
the probes are.

- Assign each station channel to a probe when adding the station, or later under **Configure**. The
  probe's own sensors then use whichever value arrived last, directly or through the station.
- A channel without an assigned probe gets its own three sensors on the station's device.
- The station also reports its battery voltage and a rough battery level in steps (100, 74, 49, 0 %).
- With all probes in the charger, the station switches its Bluetooth off and becomes unavailable.
- The station accepts one connection at a time: either Home Assistant or the manufacturer's app. Choose
  under **Connection** on the station's device:
  - **Automatic** (default): Home Assistant connects only while a probe outside the charger is not
    received directly. Otherwise it only looks in for a few seconds every ten minutes.
    A channel in use without an assigned probe counts as not received directly.
  - **Always**: stays connected, the app cannot use the station.
  - **Off**: never connects, for example to use the app with probes out of direct range.
- **Connected** shows whether Home Assistant is connected to the station right now and receives the probes
  through it. In automatic mode, it is normally off while all probes are received directly.
- Each probe has a **target temperature** (0 °C or 32 °F = none). It is stored in the station and shared with the
  app. Changing it needs a probe outside the charger and the app closed. Changes made in the app appear
  the next time Home Assistant connects. Until then, it keeps showing the last known target: in automatic
  mode usually for up to ten minutes, longer while the app is connected or the connection is off.
- Home Assistant's own **Probe Plus** integration discovers the station too, but shows only two of the
  four probes. Use one of the two integrations, not both.

## Requirements

- Home Assistant 2026.10 or newer
- A Bluetooth adapter [supported by Home Assistant](https://www.home-assistant.io/integrations/bluetooth/)
  within range of the probes or the station. Bluetooth proxies should work too, but are untested.
  The station needs an adapter or proxy that supports active connections.

## Installation

[![Open this repository in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=TiDo12345&repository=ha-outdoorchef-easy-check&category=integration)

Use the button above and continue with step 3, or start with step 1:

1. Open **Settings > Marketplace** and select **Add from link** at the top right.
2. Enter `https://github.com/TiDo12345/ha-outdoorchef-easy-check` and select **Add**.
3. Download **Outdoorchef Easy Check** and restart Home Assistant.
4. Take the probes out of the charger. They appear as discovered under
   **Settings > Devices & services**. Add each one there.

The Marketplace is what HACS became in Home Assistant 2026.11. In 2026.10, open HACS instead, choose
**Custom repositories** in the menu at the top right and add the link with type **Integration**.

To install it by hand, copy `custom_components/outdoorchef_easy_check` into the `custom_components` folder of
your configuration and restart.

A probe is named after the last four digits of its Bluetooth address. You can rename it in Home Assistant.

## Supported models

| Model | Status |
|---|---|
| Easy Check Quadro | Works |
| Charging station of the Easy Check Quadro (`FM2301+`) | Works |
| Other Easy Check models | Untested, feedback welcome |
| Gourmet Check | Not supported, uses a different format |

## Problems and other models

Please [open an issue](https://github.com/TiDo12345/ha-outdoorchef-easy-check/issues/new/choose).

- **Wrong values or connection problems:** attach the diagnostics. Open the probe or station under
  **Settings > Devices & services > Outdoorchef Easy Check** and choose **Download diagnostics**
  in its menu. The integration's own part contains no Bluetooth addresses. Look through the rest of
  the file before you post it.
- **Probe not discovered:** copy the service data for UUID `0xAE65` from
  **Settings > Devices & services > Bluetooth > Advertisement monitor**. The last six bytes are the
  Bluetooth address of your probe, replace them if you do not want to share it.

## Data format

### Probe

Service data for UUID `0xAE65`, 16 bytes:

| Byte | Content |
|---|---|
| 0–3 | `10 0c 03 e1` in all packets seen so far, meaning unknown |
| 4–5 | Core temperature in 0.1 °C, little endian |
| 6 | `aa` in all packets seen so far, meaning unknown |
| 7 | Battery in percent |
| 8–9 | Ambient temperature in 0.1 °C, little endian |
| 10–15 | Bluetooth address of the probe, reversed |

### Station

Notifications of characteristic `0xFF01`, numbers little endian:

| Start | Length | Content |
|---|---|---|
| `00 00` | 9 | Channel, battery in percent, core and ambient temperature in 0.1 °C, signal strength |
| `00 01` | 8 | Station battery in mV, then one byte per channel (1 = in use, 0 = in the charger) |
| `00 05` | 41 | Sent once after connecting: battery in mV, unknown byte, then per channel: in use, battery, core, ambient, target (`ffff` = none), unknown byte |

Commands to characteristic `0xFF02`, confirmed with `ff 00 00 00 00`: `01 03`, channel, target in 0.1 °C
sets a target, `02 03`, channel removes it.

## Credits

The station's message types and battery limits were cross-checked with
[pyprobeplus](https://github.com/pantherale0/pyprobeplus) (Apache-2.0).

## Disclaimer

This is a private project. It is not affiliated with or endorsed by Outdoorchef. Product names belong
to their owners.

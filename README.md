<p align="center">
  <img alt="" src="https://raw.githubusercontent.com/TiDo12345/ha-outdoorchef-easy-check/main/custom_components/outdoorchef_easy_check/brand/icon.png" width="110">
</p>

<h1 align="center">Outdoorchef Easy Check for Home Assistant</h1>

<p align="center">
  Unofficial Home Assistant integration for the wireless <b>Outdoorchef Easy Check</b> meat probes and
  their charging station.<br>It works locally over Bluetooth. No cloud, no app and no pairing needed.
</p>

<p align="center">
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/actions/workflows/validate.yml"><img alt="Tests, hassfest and HACS" src="https://github.com/TiDo12345/ha-outdoorchef-easy-check/actions/workflows/validate.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/blob/main/custom_components/outdoorchef_easy_check/quality_scale.yaml"><img alt="Quality scale: Platinum (self-assessed)" src="https://img.shields.io/badge/HA_Quality_Scale-Platinum_(self--assessed)-e5e4e2"></a>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/blob/main/.github/workflows/validate.yml"><img alt="Test coverage: at least 95 %" src="https://img.shields.io/badge/coverage-%E2%89%A595_%25-brightgreen"></a>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/blob/main/.github/workflows/validate.yml"><img alt="Types: mypy --strict" src="https://img.shields.io/badge/types-mypy_----strict-blue"></a>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/blob/main/ruff.toml"><img alt="Code style: Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json"></a>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/actions/workflows/codeql.yml"><img alt="Security: CodeQL" src="https://github.com/TiDo12345/ha-outdoorchef-easy-check/actions/workflows/codeql.yml/badge.svg?branch=main"></a>
  <br>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/TiDo12345/ha-outdoorchef-easy-check?color=orange"></a>
  <a href="#requirements"><img alt="Home Assistant 2026.10 or newer" src="https://img.shields.io/badge/Home_Assistant-2026.10%2B-41bdf5"></a>
  <a href="https://github.com/TiDo12345/ha-outdoorchef-easy-check/tree/main/custom_components/outdoorchef_easy_check/translations"><img alt="Languages: English, German" src="https://img.shields.io/badge/languages-EN_%7C_DE-41bdf5"></a>
  <a href="#how-the-data-is-updated"><img alt="Connection: local Bluetooth" src="https://img.shields.io/badge/connection-local_Bluetooth-0082fc"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-97ca00"></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=TiDo12345&repository=ha-outdoorchef-easy-check&category=integration"><img alt="Open this repository in the Marketplace" src="https://my.home-assistant.io/badges/marketplace_repository.svg"></a>
</p>

> **Beta.** The data format is undocumented and was derived from the four probes of one Easy Check
> Quadro set. Temperatures below 0 °C and error codes are untested. Do not rely on it for food safety.

![Tile cards with core, ambient and target temperature of two probes](https://raw.githubusercontent.com/TiDo12345/ha-outdoorchef-easy-check/main/images/dashboard.png)

*Example dashboard with tile cards and sample values. You add the cards yourself, see
[Dashboard example](#dashboard-example).*

## What you can do with it

- See the core and ambient temperature on any dashboard, phone or tablet, without the manufacturer's app.
- Get a message, a light signal or an announcement when the meat is ready, see
  [Automation example](#automation-example).
- Follow the whole cook as a graph and compare it with earlier ones.
- Set target temperatures from Home Assistant if you add the station.

## With or without the charging station

You can use the probes on their own. Adding the station is optional.

| | Probes only | Probes and station |
|---|---|---|
| Core temperature, ambient temperature, battery, signal strength, last seen | yes | yes |
| Range | probes to Home Assistant | also through the station |
| Target temperatures | no | yes |
| Station battery and connection status | no | yes |
| Bluetooth connection | none, Home Assistant only listens | one, when needed |
| Manufacturer's app | can always be used | can be used while Home Assistant is not connected |

## Sensors per probe

| Sensor | Unit |
|---|---|
| Core temperature | °C (Home Assistant converts to °F if configured) |
| Ambient temperature | °C |
| Battery | % |
| Signal strength | dBm, closer to 0 is better |
| Last seen | time of the last data, directly or through the station |

A probe becomes unavailable about two minutes after its last signal, for example in the charger.

The signal strength is disabled by default, you can enable it in the entity's settings. It shows how well Home
Assistant receives the probe directly. It is updated every 30 seconds
and is unavailable while the probe is only received through the station.

## Charging station (optional)

If you add the station (`FM2301+`), Home Assistant connects to it when needed and receives all four probes through it. This helps when the station is closer to Home Assistant than
the probes are.

- Assign each station channel to a probe when adding the station, or later under **Configure**. The
  probe's own sensors then use whichever value arrived last, directly or through the station.
- A channel without an assigned probe gets its own three sensors on the station's device.
- The station also reports a rough battery level in steps (100, 74, 49, 0 %), and, both disabled by default,
  its battery voltage and its signal strength. While connected, it keeps the last value from before the connection.
- With all probes in the charger, the station switches its Bluetooth off and becomes unavailable.
- The station accepts one connection at a time: either Home Assistant or the manufacturer's app. Choose
  under **Connection** on the station's device:
  - **Automatic** (default): Home Assistant connects only while a probe outside the charger is not
    received directly. Otherwise it only looks in for a few seconds every ten minutes.
    A channel in use without an assigned probe counts as not received directly.
  - **Always**: stays connected, the app cannot use the station.
  - **Off**: never connects, for example to use the app with probes out of direct range.
- For each probe, the station's device has two more diagnostic entities:
  - **Signal at station** (disabled by default): how well the station receives the probe, only while Home Assistant is connected.
    Changes below 5 dB are ignored.
  - **Status**: in use or in the charger. It is as current as the last connection.
- The station's software and hardware versions are shown on its device page.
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

## Dashboard example

Add a card, choose **Manual** and paste the code. Replace `eeff` and `5566` with the digits in your own entity
IDs. If you renamed a device or it is in an area, the IDs can differ more. You find them under
**Settings > Devices & services > Entities**.

One probe, works without the station. The card is hidden while the probe is in the charger:

```yaml
type: grid
columns: 2
square: false
visibility:
  - condition: state
    entity: sensor.easy_check_eeff_core_temperature
    state_not:
      - unavailable
      - unknown
cards:
  - type: tile
    entity: sensor.easy_check_eeff_core_temperature
    name: Core
    color: red
    features:
      - type: trend-graph
        hours_to_show: 3
  - type: tile
    entity: sensor.easy_check_eeff_ambient_temperature
    name: Ambient
    color: orange
    features:
      - type: trend-graph
        hours_to_show: 3
```

Target temperature and connection, only with the station:

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: number.easy_check_station_5566_easy_check_eeff_target_temperature
    name: Target
    icon: mdi:target
    color: green
    features:
      - type: numeric-input
        style: buttons
  - type: tile
    entity: binary_sensor.easy_check_station_5566_connected
    name: Station
    color: green
  - type: tile
    entity: select.easy_check_station_5566_connection
    name: Connection mode
    icon: mdi:bluetooth-settings
    color: blue
    features:
      - type: select-options
```

## Automation example

Sends a message when a probe reaches its target temperature in the station. Without the station, replace the
entity under `above` with a number such as `52` and leave out the conditions:

```yaml
alias: Meat is ready
triggers:
  - trigger: numeric_state
    entity_id: sensor.easy_check_eeff_core_temperature
    above: number.easy_check_station_5566_easy_check_eeff_target_temperature
conditions:
  - condition: numeric_state
    entity_id: number.easy_check_station_5566_easy_check_eeff_target_temperature
    above: 0
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: "The meat has reached {{ states('sensor.easy_check_eeff_core_temperature') }} °C."
```

## How the data is updated

The integration does not poll the probes. They send a packet every few seconds, and Home Assistant shows new values
immediately. Through the station, new values arrive about once per second while it is connected. The signal strength
and **Last seen** are updated every 30 seconds, **Last seen** in steps of at least one minute.

## Known limitations

- The probes have a short range, metal such as a closed grill lid shortens it further. The station or a Bluetooth
  proxy nearby helps.
- Home Assistant and the manufacturer's app cannot use the station at the same time.
- In the charger, probes send nothing and are unavailable. Their charge level is only known outside the charger.
- The probes accept no connection. Nothing can be set or updated on them.
- The station beeps by itself when a target is reached. Home Assistant cannot switch that off.
- Target temperatures need the station.

## Problems and other models

Please [open an issue](https://github.com/TiDo12345/ha-outdoorchef-easy-check/issues/new/choose).

- **Wrong values or connection problems:** attach the diagnostics. Open the probe or station under
  **Settings > Devices & services > Outdoorchef Easy Check** and choose **Download diagnostics**
  in its menu. The integration's own part contains no Bluetooth addresses. Look through the rest of
  the file before you post it.
- **Probe not discovered:** copy the service data for UUID `0xAE65` from
  **Settings > Devices & services > Bluetooth > Advertisement monitor**. The last six bytes are the
  Bluetooth address of your probe, replace them if you do not want to share it.

## Removing the integration

1. Open **Settings > Devices & services > Outdoorchef Easy Check** and delete each probe and the station with
   **Delete** in its menu.
2. Open **Settings > Marketplace**, open **Outdoorchef Easy Check** and remove it there. If you installed it by hand,
   delete the folder `custom_components/outdoorchef_easy_check` instead.
3. Restart Home Assistant.

Target temperatures remain stored in the station. Set them to 0 before if you do not need them anymore.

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

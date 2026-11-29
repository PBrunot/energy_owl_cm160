# Energy OWL CM160 — Home Assistant Integration

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)
[![Version](https://img.shields.io/github/v/release/PBrunot/energy_owl_cm160)](https://github.com/PBrunot/energy_owl_cm160/releases)
[![Tests](https://github.com/PBrunot/energy_owl_cm160/actions/workflows/tests.yml/badge.svg)](https://github.com/PBrunot/energy_owl_cm160/actions/workflows/tests.yml)
[![Validation](https://github.com/PBrunot/energy_owl_cm160/actions/workflows/validate.yml/badge.svg)](https://github.com/PBrunot/energy_owl_cm160/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/PBrunot/energy_owl_cm160)](LICENSE)
[![Issues](https://img.shields.io/github/issues/PBrunot/energy_owl_cm160)](https://github.com/PBrunot/energy_owl_cm160/issues)

Home Assistant custom integration for the **OWL CM160** USB energy monitor.
See live current, estimated power and energy, and automatically backfill missing
Energy Dashboard data from readings stored on the monitor.

![Energy OWL CM160 Device](https://github.com/user-attachments/assets/75d97f4f-463f-4380-8232-92ce58faa015)

## Features

- **Energy Dashboard backfill**, confirmed on a physical CM160. When the monitor
  supplies readings for a gap, Energy OWL adds them automatically. A substantial
  recovery sends one notification. Routine imports run silently.
- **Live sensors** for current (A), estimated power (W), and cumulative estimated
  energy (kWh). No helper entities are needed.
- **Automatic USB recovery** when the connection drops or stops receiving data.
  Use **Reconnect serial port** on the device page to reconnect immediately.

## Requirements

| Software | Minimum version |
| --- | --- |
| Home Assistant | 2026.5.2 |

Connect an OWL CM160 by USB to the machine running Home Assistant. If Home
Assistant runs in a VM or container, pass the USB device through to it.

<!-- ha-marketplace:exclude-start -->
## Installation

### HACS / Marketplace (recommended)

Energy OWL is available in the default HACS store. Starting with Home Assistant
2026.11, HACS is built in as the **Marketplace**; on earlier versions,
[install HACS](https://hacs.xyz/docs/use/) first.

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=PBrunot&repository=energy_owl_cm160&category=integration)

1. In HACS (or the Marketplace), search for **Energy OWL** and open it, or use the button above.
2. Select **Download** and confirm.
3. Restart Home Assistant.

If you previously added this repository under **Custom repositories**, you can
remove that entry; HACS now lists it by default and keeps updates working.

### Manual installation

1. Download the latest release from [GitHub Releases](https://github.com/PBrunot/energy_owl_cm160/releases).
2. Copy `custom_components/energy_owl/` into the `custom_components/` directory
   in your Home Assistant configuration folder.
3. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

1. Connect the monitor and identify the serial port as seen by Home Assistant,
   such as `/dev/ttyUSB0` on Linux or `COM3` on Windows.
2. In Home Assistant, go to **Settings → Devices & services → Add integration**.
3. Search for **Energy OWL**, enter the serial port, and submit.

Open **Configure** on the integration entry to change these options.

| Option | Default | What it does |
| --- | --- | --- |
| Import historical data | Enabled | Adds stored CM160 readings to the Energy Dashboard source alongside live energy. |
| Voltage entity (optional) | None | Uses a Home Assistant voltage sensor for live power and energy estimates. |
| Default voltage (V) | 230 V | Used for historical estimates and whenever a live voltage reading is unavailable. Set this to your nominal supply voltage. |
| Power factor statistic (optional) | None (1.0) | Applies an hourly power factor to estimated energy. See [Power factor](#power-factor). |

Use **Reconfigure** to change the serial port for the same CM160 while keeping
its existing entities and energy history.

## Energy Dashboard

1. In **Settings → Dashboards → Energy**, add a source under **Grid consumption**.
2. Select **Energy OWL CM160 (<port>) Estimated Energy** with **Import historical data**
   enabled. This source combines readings stored on the monitor with live estimates.
   If you disable historical import, select the **Energy** sensor for live energy only.
3. Use one source per monitor to avoid counting the same consumption twice.

The first history import can take several minutes. The dashboard can only backfill
periods for which the CM160 supplies readings. Keep the monitor's clock set to
Home Assistant's local time. Ambiguous or nonexistent minutes during daylight
saving changes are skipped.

Power and energy are estimated from measured current and configured voltage.
Without a power factor statistic, a power factor of 1 is assumed.

### Power factor

The CM160 measures current only, so its estimates are apparent power and energy.
Select a **Power factor statistic** to convert estimated energy (kWh) to real
energy: energy = current × voltage × power factor. The **Power** sensor is not
changed and stays apparent (current × voltage), so it can still be used to
estimate the power factor.

- Choose any Home Assistant statistic with an hourly mean, unitless or in %:
  a power factor sensor with long-term statistics, or an imported statistic.
- Sources that report late, such as power factor estimates derived from utility
  meter readings, must import statistics dated to the hours they describe. A
  sensor whose state only changes days later would be applied to the wrong hours.
- Each hour uses its hourly mean. Hours without a value yet reuse the last known
  power factor and are corrected when the value arrives. Before any value is
  known, or if the statistic becomes unavailable, 1.0 is used.
- With **Import historical data** enabled, the **Estimated Energy** statistic is
  recomputed for all stored history when a power factor is selected, changed,
  or removed, and whenever late values arrive.
- The live **Energy** sensor uses the last known power factor for new readings.
  Its running total is not corrected retroactively.
- Leading or lagging signs are ignored. Each hour applies one mean value, which
  is an approximation when the load varies within that hour.

![Home Assistant Integration](https://github.com/user-attachments/assets/20e1dcac-2248-4dd1-9a46-9dbcfda59633)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Home Assistant cannot connect | Check the serial port, USB passthrough, and serial port permissions. On Linux, the Home Assistant process may need access through the `dialout` group. |
| Live sensors show unavailable | Check the USB connection. Open the CM160 device page and press **Reconnect serial port** under **Configuration** if readings do not resume. |
| Energy Dashboard is missing history | Enable **Import historical data**, select **Estimated Energy** as the source, and allow time for the initial import. You can enable the **Historical Data Status** diagnostic entity on the CM160 device page to follow progress. |

For troubleshooting logs, open the Energy OWL integration menu and select
**Enable debug logging**. Reproduce the issue, then disable debug logging to
download the capture.

### Optional actions and automations

In **Developer Tools → Actions**, select one CM160 device as the target. You can
retrieve available history (`energy_owl.get_historical_data`), export it to a CSV
in the Home Assistant configuration folder (`energy_owl.export_historical_data_csv`),
reset history collection (`energy_owl.clear_historical_data`), or reopen the serial
connection (`energy_owl.force_reconnect`). Automations can listen for
`energy_owl_historical_data_complete` when a substantial recovery finishes.

## Removal

Delete the Energy OWL entry under **Settings → Devices & services**, then uninstall
the integration through HACS or remove its folder if you installed it manually.
Restart Home Assistant and remove the source from the Energy Dashboard if you no
longer need it. Previously recorded history is retained.

## Project links

- [Release notes](RELEASE_NOTES.md) and [earlier releases](https://github.com/PBrunot/energy_owl_cm160/releases)
- [Development and validation](docs/development.md) and [Home Assistant quality-scale audit](docs/quality-scale.md)
- [Report an issue](https://github.com/PBrunot/energy_owl_cm160/issues)
- [MIT license](LICENSE)

# Energy OWL 1.1.0b1 (beta)

This is a beta. In HACS it is offered only after enabling **Show beta versions**
for Energy OWL. Updating needs no migration; without the new option, results are
identical to 1.0.0.

- New optional **Power factor statistic** option. Estimated energy becomes
  current × voltage × power factor, using the selected statistic's hourly mean.
  The **Power** sensor stays apparent (current × voltage).
- Hours without a power factor yet reuse the last known value and are corrected
  when late values arrive, such as estimates derived from utility meter readings.
  Before any value is known, or if the statistic is unavailable, 1.0 is used.
- With historical import enabled, the **Estimated Energy** statistic is
  recomputed for all stored history when the option is selected, changed or
  removed. The live **Energy** sensor applies the last known value to new readings.
- Diagnostics report whether a power factor is configured and the value in use,
  without the statistic ID.

## Energy OWL 1.0.0

Energy OWL 1.0.0 is the first stable release. It contains no functional changes
from 0.9.9; no migration or reconfiguration is needed when updating.

- Energy OWL is available in the default HACS store, and in the Home Assistant
  **Marketplace** on versions where HACS is built in. If you previously added this
  repository under **Custom repositories**, you can remove that entry.
- The store listing is named **Energy Owl CM160 Serial port integration**.
- The README installation steps are hidden on the Marketplace page from Home
  Assistant 2026.12, where the page provides its own install button.

## Energy OWL 0.9.9

- Diagnostics read the installed `owlsensor` and `serialx` versions off the Home Assistant event loop.
- On Home Assistant versions that support serial port attribution, Energy OWL appears under **Used by** for its configured port in **Settings → Connectivity → Serial**.
- Documentation and issue links point directly to the renamed `PBrunot/energy_owl_cm160` repository.

## Energy OWL 0.9.8

- **Energy Dashboard backfill confirmed on a physical CM160.** Energy OWL
  automatically backfills missing Energy Dashboard data when the monitor supplies
  the corresponding historical minute readings. Recovered data appeared in the
  dashboard during testing, and the logs showed one completion event for the
  recovery while subsequent routine imports stayed silent.
- The README now focuses on installation, serial port and voltage configuration,
  and choosing the right Energy Dashboard source.

## Energy OWL 0.9.7

- Open your CM160 device page in Home Assistant and press **Reconnect serial port**
  under **Configuration** to close and reopen the port without restarting Home
  Assistant. The button stays available during serial outages while the entry is loaded.
- The integration UI and actions are now available in Italian and French.
- Device-targeted actions use the current device registry API and retain
  compatibility with Home Assistant 2026.5.2.
- The manifest lists Energy OWL under **Energy → Meters & monitoring**. A bundled
  owl icon provides branding in Home Assistant.

## Energy OWL 0.9.6

Energy OWL now recovers automatically after a USB disconnect. It closes the failed
serial connection and retries the configured port on subsequent polls until the
adapter returns, so normal recovery needs no Home Assistant reboot. If the driver
keeps the serial stream open while no packets arrive, Energy OWL reopens it after
five minutes of silence, including during history collection.

To reopen the port immediately, run `energy_owl.force_reconnect` in Home Assistant
under **Developer Tools → Actions** and select your CM160 as the device target.

Regression tests simulated a USB disconnect, repeated open failures, and resumed
live readings after reconnect. Both Home Assistant test suites passed with 148
tests each. Physical USB testing is pending.

## Energy OWL 0.9.5

Import routine historical minute updates silently and reserve recovery status and
notifications for substantial backfills of previously missing history.

- After initial processing, history status stays `complete` during routine minute
  updates. Internal two-minute batches continue importing without notifications.
- Enter `syncing` only after recovering at least 60 previously missing distinct
  minutes, each more than five minutes old. Counts span contiguous recovery batches
  and exclude duplicates and already imported minutes.
- Send one notification and `energy_owl_historical_data_complete` event when that
  recovery settles: no older-history activity for two minutes and no older records
  pending in the local buffer. Smaller, separate backfills remain silent.
- Retain an unfinished current historical minute and its buffer suffix until the
  minute ends. Retry retained records even when no further packet arrives.
- Prevent read/export actions from changing the imported prefix length while the
  ledger is being saved. Save-before-cleanup ordering remains intact.

## Upgrade

Update through HACS and restart Home Assistant. Existing identities, energy ledger
and Energy Dashboard source are preserved. No device reset or ledger deletion is
needed. An existing completion notification can be dismissed once.

Automations using `energy_owl_historical_data_complete` now run only for substantial
recoveries, rather than every internal import batch. `complete` does not confirm a
Recorder database commit. Records discarded by earlier versions can be recovered
only if the device supplies them again.

The fixes are based on the supplied 0.9.4 hardware capture. The November 17
hardware test confirmed Energy Dashboard backfill and the recovery completion event.
See docs/log-review-0.9.4.md for the earlier capture findings.

## Validation

146 tests pass on each of Home Assistant 2026.5.2 and 2026.10.4 with Python 3.14.
The HA 2026.11.1 runtime smoke check, pinned Ruff, local metadata validation and
`git diff --check` also pass.

New regression coverage includes real packets from the 0.9.4 capture, silent routine
batches, substantial recoveries across batches, duplicate replays, threshold edges,
failed storage, separate small backfills, unfinished-minute retention and concurrent
read/export actions. Existing coverage includes real Recorder imports and loading.

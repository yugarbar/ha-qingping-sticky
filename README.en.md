# Qingping Sticky

[Русский](README.md) | [English](README.en.md)

![Qingping Sticky](qingping-logo.png)

## Purpose

Qingping Sticky is a repackaging of the official `qingping` integration from Home Assistant Core as a custom integration. It is built from the Core baseline 2026.12.2 and distributed through HACS as a custom repository. The integration version is 1.0.0.

It talks to Qingping Bluetooth devices (including Lee Guitars branded clocks) through passively received BLE data packets; no active connection to the device is required.

## Implemented sleepy-device behavior

The Qingping CGD1 alarm clock and CGC1 desk clock transmit BLE data packets at irregular intervals. As soon as the pause exceeds the stale-data-packet timeout, the Home Assistant Bluetooth manager marks the device unavailable and all of its entities show `unavailable`, even though the last measurement is still valid.

Qingping Sticky ports the sleepy-device mechanism that `xiaomi_ble` already uses to the `qingping` integration:

- the device model is detected from the parsed BLE data packet and persisted in the config entry;
- sensors of CGD1 and CGC1 keep their last known value while no new data packets arrive, instead of going `unavailable`;
- once a data packet arrives, values update as usual.

## Supported and unsupported behavior

Supported:

- CGD1 and CGC1: entities keep their last known value during data-packet pauses (measurement sensors and signal strength).
- Other Qingping devices that transmit data packets regularly: their behavior is unchanged — when the device leaves range they still become unavailable. This is deliberate and mirrors Core behavior: stale data is not shown.

Not supported:

- installation from the default HACS catalog — see the installation section;
- active connections to devices: the integration works exclusively with passively received BLE data packets;
- Home Assistant versions other than the tested 2026.12.2 baseline are not guaranteed to work — see the warnings below.

## Important limitations before installing

> **Important.** Qingping Sticky overrides the core `qingping` integration: the copy in `custom_components` takes precedence over the version bundled with Home Assistant. After installation, automatic Core updates for the `qingping` integration stop — Home Assistant updates will no longer bring fixes and new features for this integration until the custom copy is updated manually. See "Home Assistant upgrade compatibility" for details.

## HACS installation (custom repository only)

The repository is not part of the default HACS catalog — it is installed as a custom repository only.

1. Install [HACS](https://www.hacs.xyz/) if you have not already.
2. Open HACS and select the three-dot menu → "Custom repositories".
3. Paste `https://github.com/yugarbar/ha-qingping-sticky`, pick the "Integration" category, and add the repository.
4. Install "Qingping Sticky" and restart Home Assistant.
5. Add the device: Settings → Devices & services → "Add integration" → "Qingping Sticky". The device must be within range of the Bluetooth adapter; CGD1 and CGC1 transmit data packets infrequently, so discovery may take a while.

## Manual installation

1. Download the repository as a ZIP (Code → Download ZIP) or clone it.
2. Copy the `custom_components/qingping` directory from the repository into `<config>/custom_components/qingping` on your Home Assistant instance, where `<config>` is the Home Assistant configuration directory.
3. Restart Home Assistant and add the device as described above.

## Home Assistant upgrade compatibility

- The integration is built from the Core baseline 2026.12.2. Compatibility of the custom copy with newer Home Assistant versions is not guaranteed — verify the integration after every Home Assistant upgrade. The copy lags behind the core version: upstream fixes and features apply only after this custom copy is updated.
- If a Home Assistant update changes the `qingping` integration (for example, the setup contract or library requirements), the custom copy may fail to load. In that case remove `custom_components/qingping`, restart Home Assistant, and check whether an updated build has appeared in this repository.
- After each Home Assistant upgrade, compare the baseline version in this README with your instance version.

## Verification

The commands use the stack pinned in `requirements-test.txt` (`pytest-homeassistant[bluetooth]==2026.12.2`, `qingping-ble==1.3.0`, `ruff==0.14.10`).

At runtime the integration requires `qingping-ble>=1.3.0` — the Home Assistant-compatible minimum, since Home Assistant Core already depends on the package — while the test stack above stays pinned to exactly 1.3.0 for reproducibility.

```bash
python -m pip install -r requirements-test.txt
python -m pytest tests/components/qingping/test_sleepy_device.py -q
python -m pytest tests/test_patcher_reproducibility.py tests/test_public_release.py tests/test_release_metadata.py -q
python -m ruff check .
python -m ruff format --check .
python scripts/check_public_data.py
```

The official Home Assistant behavior tests (`pytest-homeassistant`) require Linux and run only on Linux. Static checks, metadata tests, and the public-data check are platform-independent.

## Troubleshooting

- "The integration does not appear in HACS" — make sure `yugarbar/ha-qingping-sticky` was added as a custom repository with the "Integration" category.
- "The device is not discovered" — check that the Bluetooth adapter works and the device is powered on and in range. CGD1 and CGC1 transmit data packets infrequently — give discovery a couple of minutes.
- "CGD1/CGC1 sensors still show unavailable" — make sure Home Assistant was restarted after installation and that version 1.0.0 is installed; the sleepy flag is persisted after the first received data packet.
- "The integration behaves differently after a Home Assistant upgrade" — see "Home Assistant upgrade compatibility".
- "How do I return to the core integration" — delete the `custom_components/qingping` directory and restart Home Assistant: the core version becomes active again and its automatic updates resume.

## Licenses and attribution

- Integration files derived from Home Assistant Core are licensed under Apache-2.0 (copyright the Home Assistant Authors); the license text is in `LICENSE`. Files modified from upstream are marked in their headers and listed in `NOTICE`.
- Original project files (documentation, scripts, tests) are licensed under MIT; the text is in `LICENSE-MIT`.
- `NOTICE` records the license scope of every file.

## Contributing and security

- To contribute, see `CONTRIBUTING.md`.
- Report security issues privately via [GitHub security advisories](https://github.com/yugarbar/ha-qingping-sticky/security/advisories/new) — see `SECURITY.md` for instructions. Do not post access tokens, private IP addresses, or personal paths in public issues.
- Bug reports and feature requests go through the GitHub issue templates.

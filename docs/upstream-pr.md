# Upstream proposal: keep the last value for sleepy Qingping devices

This document distills the change this repository carries as a custom integration into a proposal for Home Assistant Core. It is intended as the starting point for an upstream pull request against [`home-assistant/core`](https://github.com/home-assistant/core).

## Problem

The Qingping CGD1 (Alarm Clock) and CGC1 (BT Clock Lite) are sleepy Bluetooth devices: they do not send BLE advertisements at a regular interval. Home Assistant marks a device unavailable after `FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS` seconds without an advertisement, so all sensors of the clock switch to `unavailable` even though the last measured value is still valid.

The `xiaomi_ble` integration already solves this exact problem with a `sleepy_device` flag: entities of a sleepy device keep their last known value instead of going unavailable.

## Solution

Apply the same mechanism to the `qingping` integration.

- `const.py`: add `CONF_SLEEPY_DEVICE` and `SLEEPY_DEVICE_MODELS` (CGD1, CGC1).
- `coordinator.py`: a `QingpingPassiveBluetoothProcessorCoordinator` that exposes the `sleepy_device` property, mirroring `xiaomi_ble/coordinator.py`.
- `__init__.py`: determine the device model from the parsed advertisement and persist the flag in the config entry, mirroring `xiaomi_ble/__init__.py`.
- `sensor.py` / `binary_sensor.py`: `available` returns `self.processor.coordinator.sleepy_device or super().available`.

Devices that advertise regularly are unaffected and still become unavailable when they leave range.

## Tests

A focused test module for the behavior change is included in this repository (`tests/components/qingping/test_sleepy_device.py`). The tests use the official Home Assistant test harness and are intended to run on Linux with the pinned stack from `requirements-test.txt` (see `CONTRIBUTING.md`):

- `test_sleepy_device_keeps_last_value` — the alarm clock keeps its last temperature reading after the stale advertisement timeout.
- `test_non_sleepy_device_becomes_unavailable` — the motion & light sensor still becomes `unavailable` when out of range.
- `test_sleepy_device_keeps_signal_strength` — the signal strength sensor of the sleepy clock also keeps its last value.

## Validation request

The Linux behavior test suite has not been executed in this repository; the three focused tests above are provided so they can run on Linux with the pinned official stack. Please run the **full upstream Home Assistant Core test suite** — at minimum the `qingping` and `xiaomi_ble` Bluetooth component tests — as part of the upstream review before merging. The full upstream suite was not run for this proposal.

## Notes

- This repository ships the change as a custom integration pinned to the Core baseline 2026.12.2; an upstream pull request would apply the same approach inside `homeassistant/components/qingping`.
- The `sleepy_device` precedent and its tests in `xiaomi_ble` are the reference implementation for reviewers.

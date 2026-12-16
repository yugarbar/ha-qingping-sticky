# Changelog

All notable changes to Qingping Sticky are documented in this file.

## 1.0.0 (2026-12-14)

Initial version of the public repository contents.

### Added

- Custom override of the Home Assistant Core `qingping` integration, built from the Core baseline 2026.12.2 with `qingping-ble==1.3.0`, packaged for HACS custom repositories as integration version 1.0.0.
- Sleepy-device behavior for the Qingping CGD1 and CGC1 clocks: their entities keep the last known value while BLE advertisements pause instead of going unavailable; regularly advertising devices still become unavailable when out of range, matching upstream Core behavior.
- Public integration metadata: manifest, HACS metadata, English runtime translations, code owners, issue and pull-request templates, and the security policy.
- Tests: three focused sleepy-device tests in `tests/components/qingping/test_sleepy_device.py`, release metadata tests, patcher reproducibility tests, and the public-data privacy gate (`scripts/check_public_data.py`). The official Home Assistant behavior tests require Linux.
- Licensing: upstream-derived component files under Apache-2.0, original project files under MIT; `NOTICE` lists the per-file scope.

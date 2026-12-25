# Contributing to Qingping Sticky

Thanks for your interest in improving Qingping Sticky. This document describes the scope, the pinned toolchain, and the checks every change must pass.

## Scope

- This repository ships a custom override of the core `qingping` integration. Keep behavior aligned with the documented Core baseline (2026.12.2) and document any deviation in the README files.
- Changes that belong in Home Assistant Core itself should be proposed upstream; see `docs/upstream-pr.md` for the current proposal and its validation status.
- Behavior changes must include tests. Sleepy-device behavior lives in `tests/components/qingping/test_sleepy_device.py`; release metadata, reproducibility, and privacy-gate behavior live in `tests/`.
- Keep `README.md` (English) and `README.ru.md` (Russian) synchronized: the same sections, facts, and warnings must be present in both.
- Update `NOTICE` when files are added or removed so the per-file license scope stays accurate. Upstream-derived component files are Apache-2.0; original project files are MIT.
- Do not commit private data: access tokens, `.env` files, private or LAN IP addresses, personal paths, entity IDs from a real instance, or generated artifacts. `scripts/check_public_data.py` gates this.

## Pinned test stack

Install the exact toolchain used by the project:

```bash
python -m pip install -r requirements-test.txt
```

This pins `pytest-homeassistant[bluetooth]==2026.12.2`, `qingping-ble==1.3.0`, and `ruff==0.14.10`.

## Local static checks

These checks are platform-independent:

```bash
python -m pytest tests/test_patcher_reproducibility.py tests/test_public_release.py tests/test_release_metadata.py -q
python -m ruff check .
python -m ruff format --check .
python -m compileall -q custom_components tests scripts
python scripts/check_public_data.py
```

## Official Home Assistant behavior tests

The behavior tests in `tests/components/qingping/` use the official Home Assistant test harness (`pytest-homeassistant`) and require Linux; run them on Linux with the pinned stack:

```bash
python -m pytest tests/components/qingping/test_sleepy_device.py -q
```

## Pull requests

Open a pull request using the repository template: describe the scope, include test evidence, confirm the privacy checklist, and note any upstream impact (see `docs/upstream-pr.md`).

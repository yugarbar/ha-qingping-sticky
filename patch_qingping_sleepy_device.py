"""Patch the Qingping BLE integration so sleepy devices keep their last value.

This is the upstream-quality variant of the availability patch. The naive
variant (patch_qingping_available.py) keeps *every* entity available while a
value is stored. That breaks the upstream test suite:

    tests/components/qingping/test_sensor.py::test_binary_sensor_restore_state
    tests/components/qingping/test_binary_sensor.py::test_binary_sensor_restore_state
        assert '13' == 'unavailable'

because after a restart the restored value is present in entity_data, so the
entity would stay available instead of going unavailable.

The upstream integration xiaomi_ble solves the same problem with an explicit
"sleepy device" flag: devices that do not advertise at a regular interval keep
their last known value, regular devices still go unavailable when they leave
range. This patch mirrors that design:

* const.py gains CONF_SLEEPY_DEVICE and SLEEPY_DEVICE_MODELS.
* coordinator.py is added with a coordinator that exposes `sleepy_device`.
* __init__.py detects the device model from the parsed advertisement and
  persists the sleepy flag in the config entry.
* sensor.py / binary_sensor.py keep the entity available while the device is
  sleepy.

The patch is idempotent and works on every upstream revision that keeps the
PassiveBluetoothProcessorEntity / processor.entity_data structure.

Usage:
    python patch_qingping_sleepy_device.py <path-to-qingping-package-dir>
"""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yuriy78

from __future__ import annotations

import pathlib
import sys

CONST_MARKER = "CONF_SLEEPY_DEVICE"

CONST_BLOCK = """
CONF_SLEEPY_DEVICE: Final = "sleepy_device"

# Models that do not send BLE advertisements at a regular interval. Their
# entities keep the last known value instead of going unavailable when the
# device leaves range.
SLEEPY_DEVICE_MODELS: Final = frozenset({"CGD1", "CGC1"})
"""

COORDINATOR_FILE = '''"""The Qingping coordinator."""

from collections.abc import Callable
from logging import Logger

from qingping_ble import SensorUpdate

from homeassistant.components.bluetooth import (
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
)
from homeassistant.components.bluetooth.passive_update_processor import (
    PassiveBluetoothDataProcessor,
    PassiveBluetoothProcessorCoordinator,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_SLEEPY_DEVICE


class QingpingPassiveBluetoothProcessorCoordinator(
    PassiveBluetoothProcessorCoordinator[SensorUpdate]
):
    """Define a Qingping passive bluetooth processor coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        logger: Logger,
        *,
        address: str,
        mode: BluetoothScanningMode,
        update_method: Callable[[BluetoothServiceInfoBleak], SensorUpdate],
        entry: ConfigEntry,
    ) -> None:
        """Initialize the Qingping passive bluetooth processor coordinator."""
        super().__init__(
            hass,
            logger,
            address=address,
            mode=mode,
            update_method=update_method,
        )
        self.entry = entry

    @property
    def sleepy_device(self) -> bool:
        """Return True if the device is a sleepy device."""
        return bool(self.entry.data.get(CONF_SLEEPY_DEVICE, False))


class QingpingPassiveBluetoothDataProcessor[_T](
    PassiveBluetoothDataProcessor[_T, SensorUpdate]
):
    """Define a Qingping passive bluetooth data processor."""

    coordinator: QingpingPassiveBluetoothProcessorCoordinator
'''

AVAILABLE_PROPERTY = '''
    @property
    @override
    def available(self) -> bool:
        """Return True if entity is available."""
        return self.processor.coordinator.sleepy_device or super().available
'''

PROCESSOR_IMPORT = """from .coordinator import (
    QingpingPassiveBluetoothDataProcessor,
    QingpingPassiveBluetoothProcessorCoordinator,
)"""


def _patch_const(path: pathlib.Path) -> bool:
    """Add the sleepy device constants."""
    text = path.read_text(encoding="utf-8")
    if CONST_MARKER in text:
        print("  skip const.py: already patched")
        return False

    if "from typing import Final" not in text:
        text = text.replace(
            '"""Constants for the Qingping integration."""\n',
            '"""Constants for the Qingping integration."""\n\nfrom typing import Final\n',
        )

    lines = text.rstrip("\n").splitlines()
    # DOMAIN line may or may not be annotated with Final
    for index, line in enumerate(lines):
        if line.startswith("DOMAIN"):
            lines[index] = 'DOMAIN: Final = "qingping"'
            break
    else:
        raise ValueError("DOMAIN constant not found in const.py")

    lines.append("")
    lines.append(CONST_BLOCK.strip("\n"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("  patched const.py")
    return True


def _patch_coordinator(path: pathlib.Path) -> bool:
    """Add the coordinator module."""
    if path.exists():
        print("  skip coordinator.py: already exists")
        return False
    path.write_text(COORDINATOR_FILE, encoding="utf-8", newline="\n")
    print("  added coordinator.py")
    return True


def _patch_init(path: pathlib.Path) -> bool:
    """Use the Qingping coordinator and persist the sleepy device flag."""
    text = path.read_text(encoding="utf-8")
    if "QingpingPassiveBluetoothProcessorCoordinator" in text:
        print("  skip __init__.py: already patched")
        return False

    original = text

    # Import the coordinator and the constants.
    text = text.replace(
        "from qingping_ble import QingpingBluetoothDeviceData\n",
        "from qingping_ble import QingpingBluetoothDeviceData, SensorUpdate\n",
    )
    text = text.replace(
        "from homeassistant.components.bluetooth.passive_update_processor import (\n"
        "    PassiveBluetoothProcessorCoordinator,\n"
        ")\n",
        "",
    )

    # The relative imports go last, after the homeassistant imports.
    relative_imports = (
        "from .const import CONF_SLEEPY_DEVICE, SLEEPY_DEVICE_MODELS\n"
        "from .coordinator import QingpingPassiveBluetoothProcessorCoordinator\n"
    )
    if "from .const import" not in text:
        lines = text.splitlines(keepends=True)

        # Find the last import statement in the file.
        last_import = None
        for index, line in enumerate(lines):
            if line.startswith(("from ", "import ")):
                last_import = index
        if last_import is None:
            raise ValueError("no imports found in __init__.py")

        # Walk to the end of that (possibly parenthesised) statement.
        statement_end = last_import
        depth = lines[last_import].count("(") - lines[last_import].count(")")
        while depth > 0:
            statement_end += 1
            depth += lines[statement_end].count("(") - lines[statement_end].count(")")

        lines.insert(statement_end + 1, "\n" + relative_imports)
        text = "".join(lines)

    # The config entry type now refers to the Qingping coordinator.
    text = text.replace(
        "type QingpingConfigEntry = ConfigEntry[PassiveBluetoothProcessorCoordinator]",
        "type QingpingConfigEntry = ConfigEntry[QingpingPassiveBluetoothProcessorCoordinator]",
    )

    # Replace the coordinator creation with the sleepy device aware version.
    old_create = """    data = QingpingBluetoothDeviceData()
    coordinator = entry.runtime_data = PassiveBluetoothProcessorCoordinator(
        hass,
        _LOGGER,
        address=address,
        mode=BluetoothScanningMode.PASSIVE,
        update_method=data.update,
    )"""
    new_create = """    data = QingpingBluetoothDeviceData()

    def _async_update(service_info: BluetoothServiceInfoBleak) -> SensorUpdate:
        \"\"\"Process an advertisement and track the sleepy device state.\"\"\"
        update = data.update(service_info)
        sleepy = any(
            device.model in SLEEPY_DEVICE_MODELS
            for device in update.devices.values()
            if device.model
        )
        if entry.data.get(CONF_SLEEPY_DEVICE, False) != sleepy:
            hass.config_entries.async_update_entry(
                entry,
                data=entry.data | {CONF_SLEEPY_DEVICE: sleepy},
            )
        return update

    coordinator = entry.runtime_data = QingpingPassiveBluetoothProcessorCoordinator(
        hass,
        _LOGGER,
        address=address,
        mode=BluetoothScanningMode.PASSIVE,
        update_method=_async_update,
        entry=entry,
    )"""
    if old_create not in text:
        raise ValueError("coordinator creation block not found in __init__.py")
    text = text.replace(old_create, new_create)

    # BluetoothServiceInfoBleak is needed for the type annotation.
    text = text.replace(
        "from homeassistant.components.bluetooth import BluetoothScanningMode\n",
        "from homeassistant.components.bluetooth import (\n"
        "    BluetoothScanningMode,\n"
        "    BluetoothServiceInfoBleak,\n"
        ")\n",
    )

    if text == original:
        raise ValueError("__init__.py was not modified")
    path.write_text(text, encoding="utf-8", newline="\n")
    print("  patched __init__.py")
    return True


def _patch_platform(path: pathlib.Path, value_anchor: str) -> bool:
    """Add the availability override to a platform module."""
    text = path.read_text(encoding="utf-8")
    if "def available(self)" in text:
        print(f"  skip {path.name}: already patched")
        return False

    if value_anchor not in text:
        raise ValueError(f"native value anchor not found in {path.name}")

    text = text.replace(value_anchor, value_anchor + AVAILABLE_PROPERTY)

    # Use the Qingping processor so the coordinator type is known.
    text = text.replace(
        "from homeassistant.components.bluetooth.passive_update_processor import (\n"
        "    PassiveBluetoothDataProcessor,\n"
        "    PassiveBluetoothProcessorEntity,\n"
        ")\n",
        "from homeassistant.components.bluetooth.passive_update_processor import (\n"
        "    PassiveBluetoothProcessorEntity,\n"
        ")\n",
    )
    text = text.replace(
        "from .device import device_key_to_bluetooth_entity_key\n",
        "from .coordinator import QingpingPassiveBluetoothDataProcessor\n"
        "from .device import device_key_to_bluetooth_entity_key\n",
    )
    text = text.replace(
        "PassiveBluetoothDataProcessor[float | int | None, SensorUpdate]",
        "QingpingPassiveBluetoothDataProcessor[float | int | None]",
    )
    text = text.replace(
        "PassiveBluetoothDataProcessor[bool | None, SensorUpdate]",
        "QingpingPassiveBluetoothDataProcessor[bool | None]",
    )
    text = text.replace(
        "processor = PassiveBluetoothDataProcessor(",
        "processor = QingpingPassiveBluetoothDataProcessor(",
    )

    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"  patched {path.name}")
    return True


def main() -> int:
    """Patch the qingping package in the given directory."""
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    package = pathlib.Path(sys.argv[1]).resolve()
    if not package.is_dir():
        print(f"not a directory: {package}")
        return 1

    changed = False
    changed |= _patch_const(package / "const.py")
    changed |= _patch_coordinator(package / "coordinator.py")
    changed |= _patch_init(package / "__init__.py")

    sensor_anchor = '''    @property
    @override
    def native_value(self) -> int | float | None:
        """Return the native value."""
        return self.processor.entity_data.get(self.entity_key)
'''
    binary_sensor_anchor = '''    @property
    @override
    def is_on(self) -> bool | None:
        """Return the native value."""
        return self.processor.entity_data.get(self.entity_key)
'''
    changed |= _patch_platform(package / "sensor.py", sensor_anchor)
    changed |= _patch_platform(package / "binary_sensor.py", binary_sensor_anchor)

    print("patch applied" if changed else "nothing to patch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

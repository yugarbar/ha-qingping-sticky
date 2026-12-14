"""The Qingping coordinator."""
# SPDX-License-Identifier: Apache-2.0
# Modified for Qingping Sticky; see NOTICE.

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

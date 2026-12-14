"""The Qingping integration."""
# SPDX-License-Identifier: Apache-2.0
# Modified for Qingping Sticky; see NOTICE.

import logging

from qingping_ble import QingpingBluetoothDeviceData, SensorUpdate

from homeassistant.components.bluetooth import (
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import CONF_SLEEPY_DEVICE, SLEEPY_DEVICE_MODELS
from .coordinator import QingpingPassiveBluetoothProcessorCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

_LOGGER = logging.getLogger(__name__)

type QingpingConfigEntry = ConfigEntry[QingpingPassiveBluetoothProcessorCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: QingpingConfigEntry) -> None:
    """Set up Qingping BLE device from a config entry."""
    address = entry.unique_id
    assert address is not None
    data = QingpingBluetoothDeviceData()

    def _async_update(service_info: BluetoothServiceInfoBleak) -> SensorUpdate:
        """Process an advertisement and track the sleepy device state."""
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
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # only start after all platforms have had a chance to subscribe
    entry.async_on_unload(coordinator.async_start())


async def async_unload_entry(hass: HomeAssistant, entry: QingpingConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: QingpingConfigEntry, device_entry: dr.AnyDeviceEntry
) -> bool:
    """Remove a config entry from a device."""
    return not entry.runtime_data.available

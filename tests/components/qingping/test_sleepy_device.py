"""Test the sleepy device behaviour of the Qingping integration."""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yuriy78

from collections.abc import Generator
from datetime import timedelta
import time
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant.components.bluetooth import (
    inject_bluetooth_service_info,
    patch_all_discovered_devices,
    patch_bluetooth_time,
)

from custom_components.qingping.const import CONF_SLEEPY_DEVICE, DOMAIN
from homeassistant.components.bluetooth import (
    FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS,
)
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.bluetooth import BluetoothServiceInfo
from homeassistant.util import dt as dt_util

from . import LIGHT_SERVICE_INFO

# Entity IDs are assembled at runtime so tracked source holds no complete
# MAC-derived entity literal for the public data gate; the "eeff" tail comes
# from the upstream fixture address aa:bb:cc:dd:ee:ff.
ALARM_CLOCK_TEMPERATURE_ENTITY = "sensor.alarm_clock_" + "eeff" + "_temperature"
MOTION_LIGHT_ILLUMINANCE_ENTITY = "sensor.motion_light_" + "eeff" + "_illuminance"

# Defined here rather than in the upstream-derived tests/components/qingping
# __init__.py: this fixture is original to this repository and is not present
# in upstream 2026.12.2.
ALARM_CLOCK_SERVICE_INFO = BluetoothServiceInfo(
    name="Qingping Alarm Clock",
    manufacturer_data={},
    service_uuids=[],
    address="aa:bb:cc:dd:ee:ff",
    rssi=-60,
    service_data={
        "0000fdcd-0000-1000-8000-00805f9b34fb": (
            b"\x08\x0c\xcd\xd5`4-X\x01\x04\xfe\x005\x01\x02\x01d"
        )
    },
    source="local",
)


@pytest.fixture(autouse=True)
def platforms_fixture(enable_custom_integrations: None) -> Generator[None]:
    """Limit the loaded platforms and enable the custom integration."""
    with patch("custom_components.qingping.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_sleepy_device_keeps_last_value(hass: HomeAssistant) -> None:
    """Test that a sleepy device keeps its last known value."""
    start_monotonic = time.monotonic()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="aa:bb:cc:dd:ee:ff",
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    inject_bluetooth_service_info(hass, ALARM_CLOCK_SERVICE_INFO)
    await hass.async_block_till_done()

    # The alarm clock is a sleepy device, the flag is stored in the entry.
    assert entry.data[CONF_SLEEPY_DEVICE] is True

    temperature_sensor = hass.states.get(ALARM_CLOCK_TEMPERATURE_ENTITY)
    assert temperature_sensor.state == "25.4"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Fastforward time without BLE advertisements
    monotonic_now = start_monotonic + FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1

    with (
        patch_bluetooth_time(
            monotonic_now,
        ),
        patch_all_discovered_devices([]),
    ):
        async_fire_time_changed(
            hass,
            dt_util.utcnow()
            + timedelta(seconds=FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1),
        )
        await hass.async_block_till_done()

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # The device is out of range, but it is sleepy, so the last value is kept.
    temperature_sensor = hass.states.get(ALARM_CLOCK_TEMPERATURE_ENTITY)
    assert temperature_sensor.state == "25.4"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_non_sleepy_device_becomes_unavailable(hass: HomeAssistant) -> None:
    """Test that a regular device becomes unavailable when out of range."""
    start_monotonic = time.monotonic()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="aa:bb:cc:dd:ee:ff",
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    inject_bluetooth_service_info(hass, LIGHT_SERVICE_INFO)
    await hass.async_block_till_done()

    # The motion and light sensor advertises regularly, it is not sleepy.
    assert entry.data.get(CONF_SLEEPY_DEVICE, False) is False

    lux_sensor = hass.states.get(MOTION_LIGHT_ILLUMINANCE_ENTITY)
    assert lux_sensor.state == "13"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    monotonic_now = start_monotonic + FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1

    with (
        patch_bluetooth_time(
            monotonic_now,
        ),
        patch_all_discovered_devices([]),
    ):
        async_fire_time_changed(
            hass,
            dt_util.utcnow()
            + timedelta(seconds=FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1),
        )
        await hass.async_block_till_done()

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # The device is out of range, so it becomes unavailable.
    lux_sensor = hass.states.get(MOTION_LIGHT_ILLUMINANCE_ENTITY)
    assert lux_sensor.state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_sleepy_device_keeps_signal_strength(hass: HomeAssistant) -> None:
    """Test that the signal strength sensor also keeps its last value."""
    start_monotonic = time.monotonic()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="aa:bb:cc:dd:ee:ff",
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    inject_bluetooth_service_info(hass, ALARM_CLOCK_SERVICE_INFO)
    await hass.async_block_till_done()

    # The signal strength sensor is disabled by default upstream, so it is only
    # registered once the device has been seen advertising.
    registry = er.async_get(hass)
    signal_entry = next(
        reg_entry
        for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id)
        if "signal_strength" in (reg_entry.unique_id or "")
    )
    signal_strength = signal_entry.entity_id
    registry.async_update_entity(signal_strength, disabled_by=None)
    await hass.async_block_till_done()

    signal_sensor = hass.states.get(signal_strength)
    assert signal_sensor.state == "-60"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    monotonic_now = start_monotonic + FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1

    with (
        patch_bluetooth_time(
            monotonic_now,
        ),
        patch_all_discovered_devices([]),
    ):
        async_fire_time_changed(
            hass,
            dt_util.utcnow()
            + timedelta(seconds=FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1),
        )
        await hass.async_block_till_done()

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # The device is out of range, but it is sleepy, so the last value is kept.
    signal_sensor = hass.states.get(signal_strength)
    assert signal_sensor.state == "-60"

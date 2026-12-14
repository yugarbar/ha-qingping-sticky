"""Constants for the Qingping integration."""
# SPDX-License-Identifier: Apache-2.0
# Modified for Qingping Sticky; see NOTICE.

from typing import Final

DOMAIN: Final = "qingping"

CONF_SLEEPY_DEVICE: Final = "sleepy_device"

# Models that do not send BLE advertisements at a regular interval. Their
# entities keep the last known value instead of going unavailable when the
# device leaves range.
SLEEPY_DEVICE_MODELS: Final = frozenset({"CGD1", "CGC1"})

"""Polls the Molekule cloud."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import MolekuleAuthError, MolekuleClient, MolekuleError, is_humidifier

_LOGGER = logging.getLogger(__name__)
DOMAIN = "molekule"


class MolekuleCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Holds the raw device records, each with a "readings" dict added."""

    def __init__(self, hass, entry: ConfigEntry, client: MolekuleClient) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN,
            update_interval=timedelta(seconds=60),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            devices = await self.client.async_devices()
        except MolekuleAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except MolekuleError as err:
            raise UpdateFailed(str(err)) from err
        for serial, device in devices.items():
            device["readings"] = {}
            if is_humidifier(device) or not online(device):
                continue
            try:
                device["readings"] = await self.client.async_readings(serial)
            except MolekuleError as err:
                _LOGGER.debug("No sensor data: %s", err)
        return devices


def online(device: dict) -> bool:
    """The API sends the text "true" or "false"."""
    return str(device.get("online")).lower() == "true"


class MolekuleEntity(CoordinatorEntity[MolekuleCoordinator]):
    """An entity of one device; unavailable while the device is offline."""

    _attr_has_entity_name = True
    _needs_online = True

    def __init__(self, coordinator: MolekuleCoordinator, serial: str, key: str) -> None:
        super().__init__(coordinator)
        self._serial = serial
        self._attr_unique_id = f"{serial}_{key}"
        device = self.device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer="Molekule",
            name=device.get("name") or device.get("model"),
            model=device.get("model"),
            serial_number=serial,
            sw_version=device.get("firmwareVersion") or None,
        )

    @property
    def device(self) -> dict:
        """Return the latest record of this device."""
        return self.coordinator.data[self._serial]

    @property
    def available(self) -> bool:
        """Return whether there is current data."""
        return (
            super().available
            and self._serial in self.coordinator.data
            and (not self._needs_online or online(self.device))
        )

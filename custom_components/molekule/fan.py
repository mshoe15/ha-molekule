"""Purifier control."""

import math

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.percentage import (
    percentage_to_ranged_value,
    ranged_value_to_percentage,
)

from .api import MolekuleError, is_humidifier, to_float
from .coordinator import MolekuleEntity

SPEEDS = (1, 6)  # 1-5, and 6 is Deep Clean


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Add a fan per purifier. The Glow has no known commands."""
    coordinator = entry.runtime_data
    async_add_entities(
        MolekuleFan(coordinator, serial, "fan")
        for serial, device in coordinator.data.items()
        if not is_humidifier(device)
    )


class MolekuleFan(MolekuleEntity, FanEntity):
    """A purifier."""

    _attr_name = None
    _attr_speed_count = SPEEDS[1]
    _attr_preset_modes = ["auto", "silent"]  # noqa: RUF012
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.PRESET_MODE
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )

    @property
    def is_on(self) -> bool | None:
        """Return whether the purifier runs."""
        mode = self.device.get("mode")
        return mode.lower() != "off" if mode else None

    @property
    def percentage(self) -> int | None:
        """Return the speed."""
        if self.is_on is False:
            return 0
        speed = to_float(self.device.get("fanspeed"))
        if speed is None or speed < 1:
            return None  # the cloud sends 0 in auto modes while the fan runs
        return ranged_value_to_percentage(SPEEDS, min(speed, SPEEDS[1]))

    @property
    def preset_mode(self) -> str | None:
        """Return the active Auto Protect mode."""
        if str(self.device.get("mode")).lower() != "smart":
            return None
        return "silent" if str(self.device.get("silent")) == "1" else "auto"

    async def _send(self, action: str, body: dict, **expected: str) -> None:
        try:
            await self.coordinator.client.async_action(self._serial, action, body)
        except MolekuleError as err:
            raise HomeAssistantError(f"Molekule command failed: {err}") from err
        # Show the result now; the next poll corrects it if it did not take.
        self.device.update(expected)
        self.async_write_ha_state()

    async def async_turn_on(self, percentage=None, preset_mode=None, **kwargs) -> None:
        """Turn on, optionally at a speed or in a mode."""
        if not self.is_on:
            await self._send("set-power-status", {"status": "on"}, mode="manual")
        if preset_mode:
            await self.async_set_preset_mode(preset_mode)
        elif percentage:
            await self.async_set_percentage(percentage)

    async def async_turn_off(self, **kwargs) -> None:
        """Turn off."""
        await self._send("set-power-status", {"status": "off"}, mode="off")

    async def async_set_percentage(self, percentage: int) -> None:
        """Set a manual speed."""
        if percentage == 0:
            await self.async_turn_off()
            return
        if not self.is_on:
            await self._send("set-power-status", {"status": "on"}, mode="manual")
        speed = math.ceil(percentage_to_ranged_value(SPEEDS, percentage))
        await self._send(
            "set-fan-speed", {"fanSpeed": speed}, fanspeed=str(speed), mode="manual"
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Start Auto Protect."""
        if not self.is_on:
            await self._send("set-power-status", {"status": "on"}, mode="manual")
        silent = "1" if preset_mode == "silent" else "0"
        await self._send("enable-smart-mode", {"silent": silent}, mode="smart", silent=silent)

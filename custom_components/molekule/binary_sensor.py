"""Cloud connection of each device."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .coordinator import MolekuleEntity, online


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Add one per device, the Glow included."""
    coordinator = entry.runtime_data
    async_add_entities(MolekuleOnline(coordinator, s, "online") for s in coordinator.data)


class MolekuleOnline(MolekuleEntity, BinarySensorEntity):
    """Whether the Molekule cloud sees the device."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _needs_online = False

    @property
    def is_on(self) -> bool:
        """Return the connection state."""
        return online(self.device)

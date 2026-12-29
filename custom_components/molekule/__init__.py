"""Molekule PECOAir+ and Glow for Home Assistant."""

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MolekuleClient
from .coordinator import MolekuleCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.FAN, Platform.SENSOR]


async def async_setup_entry(hass, entry) -> bool:
    """Set up a Molekule account."""
    client = MolekuleClient(
        async_get_clientsession(hass), entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD], hass.async_add_executor_job,
    )
    entry.runtime_data = MolekuleCoordinator(hass, entry, client)
    await entry.runtime_data.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry) -> bool:
    """Unload a Molekule account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

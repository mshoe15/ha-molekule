"""Sign-in form."""

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import MolekuleAuthError, MolekuleClient, MolekuleError
from .coordinator import DOMAIN

PASSWORD = {
    vol.Required(CONF_PASSWORD): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    )
}


class MolekuleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the Molekule app login."""

    async def _error(self, username: str, password: str) -> dict[str, str]:
        client = MolekuleClient(
            async_get_clientsession(self.hass), username, password,
            self.hass.async_add_executor_job,
        )
        try:
            await client.async_devices()
        except MolekuleAuthError:
            return {"base": "invalid_auth"}
        except MolekuleError:
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(self, user_input=None):
        """Add an account."""
        errors = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            await self.async_set_unique_id(username.lower())
            self._abort_if_unique_id_configured()
            errors = await self._error(username, user_input[CONF_PASSWORD])
            if not errors:
                return self.async_create_entry(
                    title="Molekule", data={**user_input, CONF_USERNAME: username}
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_USERNAME): str, **PASSWORD}),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data):
        """The saved password stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Ask for the new password."""
        errors = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            errors = await self._error(entry.data[CONF_USERNAME], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema(PASSWORD), errors=errors
        )

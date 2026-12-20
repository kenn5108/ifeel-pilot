"""Configuration d'une pièce iFeel Pilot."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import (
    CONF_BAND_HIGH, CONF_BAND_LOW, CONF_CLIMATE, CONF_FALLBACK_TARGET, CONF_GROUP, CONF_KEEPALIVE,
    CONF_MIN_OFF, CONF_MIN_ON, CONF_NAME, CONF_PROFILE, CONF_REMOTE, CONF_ROOM_SENSOR, CONF_STAGGER,
    CONF_TARGET_SENSOR, CONF_WINDOW_SENSOR, DEFAULTS, DOMAIN,
)
from .controller import PROFILES


def _num(lo, hi, step, unit=None):
    return sel.NumberSelector(sel.NumberSelectorConfig(min=lo, max=hi, step=step, mode="box", unit_of_measurement=unit))


def _entities_schema(d: dict) -> dict:
    def opt(key):
        return {"suggested_value": d.get(key)} if d.get(key) else {}
    return {
        vol.Required(CONF_ROOM_SENSOR, default=d.get(CONF_ROOM_SENSOR, vol.UNDEFINED)): sel.EntitySelector(
            sel.EntitySelectorConfig(domain="sensor", device_class="temperature")),
        vol.Required(CONF_CLIMATE, default=d.get(CONF_CLIMATE, vol.UNDEFINED)): sel.EntitySelector(
            sel.EntitySelectorConfig(domain="climate")),
        vol.Required(CONF_REMOTE, default=d.get(CONF_REMOTE, vol.UNDEFINED)): sel.EntitySelector(
            sel.EntitySelectorConfig(domain="remote")),
        vol.Optional(CONF_TARGET_SENSOR, description=opt(CONF_TARGET_SENSOR)): sel.EntitySelector(
            sel.EntitySelectorConfig(domain=["sensor", "input_number", "number"])),
        vol.Required(CONF_FALLBACK_TARGET, default=d.get(CONF_FALLBACK_TARGET, DEFAULTS[CONF_FALLBACK_TARGET])): _num(15, 25, 0.5, "°C"),
        vol.Optional(CONF_WINDOW_SENSOR, description=opt(CONF_WINDOW_SENSOR)): sel.EntitySelector(
            sel.EntitySelectorConfig(domain="binary_sensor")),
        vol.Required(CONF_GROUP, default=d.get(CONF_GROUP, DEFAULTS[CONF_GROUP])): str,
    }


class IFeelPilotFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_CLIMATE])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        schema = vol.Schema({vol.Required(CONF_NAME): str, **_entities_schema({})})
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(entry):
        return OptionsFlow()


class OptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        d = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options}
        schema = vol.Schema({
            **_entities_schema(d),
            vol.Required(CONF_PROFILE, default=d[CONF_PROFILE]): sel.SelectSelector(
                sel.SelectSelectorConfig(options=list(PROFILES), translation_key="profile")),
            vol.Required(CONF_BAND_LOW, default=d[CONF_BAND_LOW]): _num(0.1, 1.5, 0.1, "°C"),
            vol.Required(CONF_BAND_HIGH, default=d[CONF_BAND_HIGH]): _num(0.0, 1.5, 0.1, "°C"),
            vol.Required(CONF_MIN_ON, default=d[CONF_MIN_ON]): _num(3, 60, 1, "min"),
            vol.Required(CONF_MIN_OFF, default=d[CONF_MIN_OFF]): _num(3, 60, 1, "min"),
            vol.Required(CONF_STAGGER, default=d[CONF_STAGGER]): _num(0, 30, 1, "min"),
            vol.Required(CONF_KEEPALIVE, default=d[CONF_KEEPALIVE]): _num(60, 540, 30, "s"),
        })
        return self.async_show_form(step_id="init", data_schema=schema)

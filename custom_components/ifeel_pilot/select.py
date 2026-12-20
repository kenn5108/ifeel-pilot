from __future__ import annotations

from homeassistant.components.select import SelectEntity

from .controller import PROFILES
from .entity import PilotEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ProfileSelect(entry.runtime_data)])


class ProfileSelect(PilotEntity, SelectEntity):
    _attr_icon = "mdi:speedometer"
    _attr_options = list(PROFILES)

    def __init__(self, pilot):
        super().__init__(pilot, "profil", "Profil de puissance")

    @property
    def current_option(self) -> str:
        return self.pilot.profile

    async def async_select_option(self, option: str) -> None:
        await self.pilot.async_set_profile(option)

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .entity import PilotEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([PilotSwitch(entry.runtime_data)])


class PilotSwitch(PilotEntity, SwitchEntity):
    _attr_icon = "mdi:thermostat-auto"

    def __init__(self, pilot):
        super().__init__(pilot, "pilotage", "Pilotage")

    @property
    def is_on(self) -> bool:
        return self.pilot.enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.pilot.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.pilot.async_set_enabled(False)

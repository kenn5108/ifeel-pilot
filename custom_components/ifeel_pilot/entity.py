from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL_UPDATE
from .pilot import RoomPilot


class PilotEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, pilot: RoomPilot, key: str, name: str) -> None:
        self.pilot = pilot
        self._attr_unique_id = f"{pilot.entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, pilot.entry.entry_id)},
            name=f"iFeel Pilot – {pilot.name}",
            manufacturer="iFeel Pilot",
            model="Pilotage AUX par I-FEEL",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(
            self.hass, SIGNAL_UPDATE.format(self.pilot.entry.entry_id), self.async_write_ha_state))

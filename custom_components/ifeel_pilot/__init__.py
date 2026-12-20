"""iFeel Pilot : pilotage de splits AUX par la température I-FEEL."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .pilot import RoomPilot


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {"group_starts": {}})
    pilot = RoomPilot(hass, entry)
    await pilot.async_start()
    hass.data[DOMAIN][entry.entry_id] = pilot
    entry.runtime_data = pilot
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    pilot: RoomPilot = hass.data[DOMAIN].pop(entry.entry_id)
    await pilot.async_stop()
    return ok

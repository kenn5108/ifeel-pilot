from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service, async_fire_time_changed
from homeassistant.util import dt as dt_util
from datetime import timedelta

from custom_components.ifeel_pilot.const import DOMAIN

DATA = {"name": "Chambre 1", "room_sensor": "sensor.ch1_t", "climate": "climate.ch1",
        "remote": "remote.rm1", "target_sensor": "sensor.roommind_ch1_target", "fallback_target": 20.0,
        "window_sensor": "binary_sensor.win1", "group": "g"}

def _climate(hass, action="idle", sp=21):
    hass.states.async_set("climate.ch1", "heat", {"temperature": sp, "hvac_action": action, "fan_mode": "mute",
                                                  "preset_mode": "none", "swing_mode": "off"})

async def test_flow(hass: HomeAssistant):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] == "form"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DATA)
    assert r["type"] == "create_entry"

async def test_pilot(hass: HomeAssistant):
    calls = async_mock_service(hass, "remote", "send_command")
    hass.states.async_set("sensor.ch1_t", "19.8", {"device_class": "temperature"})
    hass.states.async_set("sensor.roommind_ch1_target", "20.5")
    hass.states.async_set("binary_sensor.win1", "off")
    hass.states.async_set("remote.rm1", "on")
    _climate(hass)
    e = MockConfigEntry(domain=DOMAIN, data=DATA); e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    st = hass.states.get("sensor.ifeel_pilot_chambre_1_etat")
    assert st.state == "démarrage", st
    assert calls and calls[-1].data["command"].startswith("b64:")
    assert hass.states.get("sensor.ifeel_pilot_chambre_1_valeur_i_feel_envoyee").state == "19"
    assert hass.states.get("sensor.ifeel_pilot_chambre_1_cible").state == "20.5"
    # le split démarre
    _climate(hass, "heating"); await hass.async_block_till_done()
    st = hass.states.get("sensor.ifeel_pilot_chambre_1_etat"); assert st.state == "chauffe", st
    # fenêtre ouverte -> arrêt forcé
    hass.states.async_set("binary_sensor.win1", "on"); await hass.async_block_till_done()
    assert hass.states.get("sensor.ifeel_pilot_chambre_1_etat").state == "fenêtre ouverte"
    assert hass.states.get("sensor.ifeel_pilot_chambre_1_valeur_i_feel_envoyee").state == "24"
    # pilotage coupé
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.ifeel_pilot_chambre_1_pilotage"}, blocking=True)
    assert hass.states.get("sensor.ifeel_pilot_chambre_1_etat").state == "désactivé"
    await hass.services.async_call("select", "select_option", {"entity_id": "select.ifeel_pilot_chambre_1_profil_de_puissance", "option": "boost"}, blocking=True)
    assert hass.states.get("select.ifeel_pilot_chambre_1_profil_de_puissance").state == "boost"
    names = sorted(s.entity_id for s in hass.states.async_all() if "ifeel_pilot" in s.entity_id)
    print("\n".join(names))
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_fallback_last_temp(hass: HomeAssistant):
    async_mock_service(hass, "remote", "send_command")
    hass.states.async_set("sensor.ch1_t", "21.9"); hass.states.async_set("sensor.roommind_ch1_target", "20.5")
    hass.states.async_set("remote.rm1", "on"); _climate(hass)
    e = MockConfigEntry(domain=DOMAIN, data=DATA); e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id); await hass.async_block_till_done()
    hass.states.async_set("sensor.ch1_t", "unknown"); await hass.async_block_till_done()
    assert hass.states.get("sensor.ifeel_pilot_chambre_1_etat").state == "repos"
    assert await hass.config_entries.async_unload(e.entry_id)

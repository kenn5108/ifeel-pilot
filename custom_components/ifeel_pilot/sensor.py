from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfTemperature, UnitOfTime

from .entity import PilotEntity
from .pilot import RoomPilot

C = UnitOfTemperature.CELSIUS
RATE = "°C/h"


@dataclass(frozen=True)
class Desc:
    key: str
    name: str
    value: Callable[[RoomPilot], Any]
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    icon: str | None = None
    attrs: Callable[[RoomPilot], dict] | None = None
    diagnostic: bool = False


def _r(v, n=1):
    return None if v is None else round(v, n)


def _today(p: RoomPilot) -> dict:
    return p.stats.today.summary()


def _etat_attrs(p: RoomPilot) -> dict:
    d = p.decision
    return {
        "raison": d.reason if d else None,
        "puissance": d.power if d else None,
        "chauffe_demandee": d.calling if d else None,
        "source_cible": p.target_source,
        "profil": p.profile,
    }


def _bilan(p: RoomPilot) -> str | None:
    y = p.stats.yesterday
    if not y:
        return None
    s = y.summary()
    return (f"{s['cycles']} cycles · {s['chauffe_min']} min de chauffe · "
            f"{s['confort_pct']} % dans ±0,5 °C · écart moyen {s['ecart_moyen']:.2f} °C").replace(".", ",")


def _cycle(p: RoomPilot) -> str | None:
    c = p.stats.last_cycle
    if not c:
        return None
    txt = f"fin {c.get('fin')} · {c['duree_min']} min · {c['t_debut']} → {c['t_fin']} °C"
    if c.get("pic") is not None:
        txt += f" (pic {c['pic']} °C)"
    return txt.replace(".", ",")


L = lambda p: p.stats.learned  # noqa: E731
DIAG = dict(diagnostic=True)

SENSORS = (
    Desc("etat", "État", lambda p: p.decision.phase if p.decision else None, icon="mdi:information-outline", attrs=_etat_attrs),
    Desc("cible", "Cible", lambda p: p.target, C, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, "mdi:target"),
    Desc("ecart", "Écart à la cible", lambda p: None if p.room_temp is None else _r(p.room_temp - p.target),
         C, None, SensorStateClass.MEASUREMENT, "mdi:plus-minus-variant"),
    Desc("prevision", "Température prévue", lambda p: _r(p.decision.predicted) if p.decision else None,
         C, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, "mdi:crystal-ball"),
    Desc("ifeel", "Valeur I-FEEL envoyée", lambda p: p.last_sent, C, None, SensorStateClass.MEASUREMENT, "mdi:remote"),
    Desc("pente", "Tendance", lambda p: _r(p.slope.slope_h(), 2), RATE, None, SensorStateClass.MEASUREMENT, "mdi:trending-up"),
    Desc("cycles_jour", "Cycles aujourd'hui", lambda p: _today(p)["cycles"], None, None, SensorStateClass.TOTAL_INCREASING, "mdi:sync"),
    Desc("chauffe_jour", "Chauffe aujourd'hui", lambda p: _today(p)["chauffe_min"], UnitOfTime.MINUTES,
         SensorDeviceClass.DURATION, SensorStateClass.TOTAL_INCREASING, "mdi:fire"),
    Desc("taux_marche", "Taux de marche aujourd'hui", lambda p: _today(p)["taux_marche_pct"], PERCENTAGE,
         None, SensorStateClass.MEASUREMENT, "mdi:percent"),
    Desc("confort_jour", "Confort aujourd'hui", lambda p: _today(p)["confort_pct"], PERCENTAGE,
         None, SensorStateClass.MEASUREMENT, "mdi:emoticon-happy-outline"),
    Desc("ecart_moyen_jour", "Écart moyen aujourd'hui", lambda p: _today(p)["ecart_moyen"], C,
         None, SensorStateClass.MEASUREMENT, "mdi:chart-bell-curve"),
    Desc("bilan_hier", "Bilan d'hier", _bilan, icon="mdi:calendar-check",
         attrs=lambda p: p.stats.yesterday.summary() if p.stats.yesterday else {}),
    Desc("dernier_cycle", "Dernier cycle", _cycle, icon="mdi:history", attrs=lambda p: p.stats.last_cycle or {}),
    Desc("depassement", "Dépassement moyen", lambda p: L(p).overshoot, C, None, SensorStateClass.MEASUREMENT, "mdi:arrow-collapse-up"),
    Desc("creux", "Creux moyen", lambda p: L(p).undershoot, C, None, SensorStateClass.MEASUREMENT, "mdi:arrow-collapse-down"),
    Desc("vitesse_chauffe", "Vitesse de chauffe", lambda p: L(p).heat_rate, RATE, None, SensorStateClass.MEASUREMENT, "mdi:thermometer-chevron-up", **DIAG),
    Desc("vitesse_refroidissement", "Vitesse de refroidissement", lambda p: L(p).cool_rate, RATE, None, SensorStateClass.MEASUREMENT, "mdi:thermometer-chevron-down", **DIAG),
    Desc("anticipation_arret", "Anticipation à l'arrêt", lambda p: _r(L(p).k_stop_h * 60), UnitOfTime.MINUTES, None, SensorStateClass.MEASUREMENT, "mdi:clock-fast", **DIAG),
    Desc("anticipation_demarrage", "Anticipation au démarrage", lambda p: _r(L(p).k_start_h * 60), UnitOfTime.MINUTES, None, SensorStateClass.MEASUREMENT, "mdi:clock-start", **DIAG),
    Desc("duree_cycle", "Durée moyenne de chauffe", lambda p: L(p).cycle_minutes, UnitOfTime.MINUTES, None, SensorStateClass.MEASUREMENT, "mdi:timer-outline", **DIAG),
)


async def async_setup_entry(hass, entry, async_add_entities):
    pilot = entry.runtime_data
    async_add_entities(PilotSensor(pilot, d) for d in SENSORS)


class PilotSensor(PilotEntity, SensorEntity):
    def __init__(self, pilot: RoomPilot, desc: Desc) -> None:
        super().__init__(pilot, desc.key, desc.name)
        self.desc = desc
        self._attr_native_unit_of_measurement = desc.unit
        self._attr_device_class = desc.device_class
        self._attr_state_class = desc.state_class
        self._attr_icon = desc.icon
        if desc.diagnostic:
            from homeassistant.const import EntityCategory
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.desc.value(self.pilot)

    @property
    def extra_state_attributes(self):
        return self.desc.attrs(self.pilot) if self.desc.attrs else None

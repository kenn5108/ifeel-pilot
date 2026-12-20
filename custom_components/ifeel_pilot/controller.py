"""Logique de pilotage d'un split AUX par la seule valeur I-FEEL.

Aucune dépendance à Home Assistant : ce module est testable seul.

Comportement observé du split AUX en chauffage (consigne Sp, valeur I-FEEL reçue F) :
  * il démarre quand F <= Sp - 1 ;
  * il s'arrête quand F >= Sp + 2 ;
  * entre les deux, il garde son état ;
  * l'inverter module selon l'écart Sp - F.

On garde donc la consigne du split fixe (pas de bip) et on choisit F :
  * démarrage : Sp - 2 ;
  * arrêt     : Sp + 3 ;
  * en chauffe : Sp - 2 … Sp + 1 selon la puissance voulue ;
  * au repos   : Sp + 1.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PROFILE_SOFT = "doux"
PROFILE_NORMAL = "normal"
PROFILE_BOOST = "boost"
PROFILES = (PROFILE_SOFT, PROFILE_NORMAL, PROFILE_BOOST)

# Écarts (cible - prévision, °C) au-delà desquels on passe en puissance forte / moyenne / douce
_PROFILE_STEPS = {
    PROFILE_SOFT: (1.5, 0.8, 0.3),
    PROFILE_NORMAL: (1.0, 0.4, 0.0),
    PROFILE_BOOST: (0.6, 0.2, -0.2),
}
INTEGRAL_GAIN_H = 1.0   # °C d'écart corrigé par °C·h d'erreur cumulée
INTEGRAL_MAX = 0.8

START_OFFSET = -2
STOP_OFFSET = 3
IDLE_OFFSET = 1

PHASE_DISABLED = "désactivé"
PHASE_NOT_READY = "split pas en chauffage"
PHASE_NO_DATA = "sonde indisponible"
PHASE_WINDOW = "fenêtre ouverte"
PHASE_IDLE = "repos"
PHASE_WAIT_STAGGER = "attente (décalage)"
PHASE_WAIT_MIN_OFF = "repos (anti-court-cycle)"
PHASE_STARTING = "démarrage"
PHASE_HEATING = "chauffe"
PHASE_STOPPING = "arrêt en cours"

POWER_LABELS = {-2: "forte", -1: "moyenne", 0: "douce", 1: "minimale"}


@dataclass
class Settings:
    band_low: float = 0.4        # démarrer quand la prévision passe sous cible - band_low
    band_high: float = 0.3       # arrêter quand la prévision dépasse cible + band_high
    min_on_s: int = 900
    min_off_s: int = 720
    stagger_s: int = 240         # décalage de démarrage entre pièces du même groupe
    max_anticipation: float = 1.0


@dataclass
class Inputs:
    now: float                    # secondes (horloge monotone ou epoch)
    room_temp: float | None
    target: float
    split_setpoint: int
    hvac_action: str | None
    ready: bool = True            # split en chauffage, preset none, swing off
    enabled: bool = True
    window_open: bool = False
    slope_h: float = 0.0          # pente de la température de pièce, °C/h
    k_stop_h: float = 0.05        # anticipation apprise côté arrêt (h)
    k_start_h: float = 0.05       # anticipation apprise côté démarrage (h)
    profile: str = PROFILE_SOFT
    last_group_start: float | None = None  # dernier démarrage d'une autre pièce


@dataclass
class Decision:
    ifeel: int | None
    phase: str
    reason: str
    predicted: float | None = None
    calling: bool = False
    started: bool = False
    stopped: bool = False
    power: str | None = None


@dataclass
class RoomController:
    settings: Settings = field(default_factory=Settings)
    calling: bool = False
    last_switch: float | None = None
    integral: float = 0.0
    _last_now: float | None = None

    def _since_switch(self, now: float) -> float:
        return float("inf") if self.last_switch is None else now - self.last_switch

    def step(self, i: Inputs) -> Decision:
        s = self.settings
        sp = i.split_setpoint

        if not i.enabled:
            self.calling = False
            return Decision(None, PHASE_DISABLED, "pilotage coupé : aucune trame envoyée")
        if not i.ready:
            self.calling = False
            return Decision(None, PHASE_NOT_READY, "le split doit être en chauffage, sans preset ni oscillation")
        if i.room_temp is None:
            return Decision(None, PHASE_NO_DATA, "pas de température de pièce récente")

        room = i.room_temp
        dt = 0.0 if self._last_now is None else max(0.0, min(i.now - self._last_now, 600))
        self._last_now = i.now
        k = i.k_stop_h if i.slope_h > 0 else i.k_start_h
        anticip = max(-s.max_anticipation, min(s.max_anticipation, i.slope_h * k))
        pred = room + anticip
        heating = i.hvac_action == "heating"
        since = self._since_switch(i.now)
        started = stopped = False

        if i.window_open:
            if self.calling:
                stopped = True
            self.calling = False
            self.last_switch = i.now if stopped else self.last_switch
            return Decision(sp + STOP_OFFSET, PHASE_WINDOW, "fenêtre ouverte : split forcé à l'arrêt",
                            pred, False, False, stopped)

        wait_phase = None
        reason = ""
        if self.calling:
            if pred >= i.target + s.band_high and (since >= s.min_on_s or room >= i.target + 1.0):
                self.calling = False
                self.last_switch = i.now
                stopped = True
                reason = f"prévision {pred:.1f} °C ≥ cible + {s.band_high:.1f}"
        else:
            if pred <= i.target - s.band_low:
                urgent = room <= i.target - 1.0
                stagger_block = (
                    i.last_group_start is not None
                    and i.now - i.last_group_start < s.stagger_s
                    and i.target - room < 0.8
                )
                if since < s.min_off_s and not urgent:
                    wait_phase = PHASE_WAIT_MIN_OFF
                    reason = f"arrêt il y a {since / 60:.0f} min, attente {s.min_off_s / 60:.0f} min"
                elif stagger_block:
                    wait_phase = PHASE_WAIT_STAGGER
                    reason = "une autre pièce vient de démarrer"
                else:
                    self.calling = True
                    self.last_switch = i.now
                    started = True
                    reason = f"prévision {pred:.1f} °C ≤ cible − {s.band_low:.1f}"

        if self.calling:
            if not heating and self._since_switch(i.now) < 300:
                return Decision(sp + START_OFFSET, PHASE_STARTING, reason or "relance du split",
                                pred, True, started, False, POWER_LABELS[-2])
            if not heating:
                return Decision(sp + START_OFFSET, PHASE_STARTING,
                                "le split ne démarre pas encore (dégivrage ou groupe occupé ?)",
                                pred, True, started, False, POWER_LABELS[-2])
            err = i.target - pred
            # correction lente : si la pièce reste sous la cible, on monte la puissance
            self.integral += INTEGRAL_GAIN_H * (i.target - room) * dt / 3600
            self.integral = max(-INTEGRAL_MAX, min(INTEGRAL_MAX, self.integral))
            e = err + self.integral
            hi, mid, lo = _PROFILE_STEPS.get(i.profile, _PROFILE_STEPS[PROFILE_SOFT])
            off = -2 if e > hi else -1 if e > mid else 0 if e > lo else 1
            return Decision(sp + off, PHASE_HEATING,
                            reason or f"écart prévu {err:+.1f} °C, puissance {POWER_LABELS[off]}",
                            pred, True, started, False, POWER_LABELS[off])

        self.integral *= 0.999 ** dt  # se vide doucement au repos
        if heating:
            return Decision(sp + STOP_OFFSET, PHASE_STOPPING, reason or "arrêt demandé au split",
                            pred, False, False, stopped)
        return Decision(sp + IDLE_OFFSET, wait_phase or PHASE_IDLE,
                        reason or f"prévision {pred:.1f} °C dans la plage", pred, False, False, stopped)

"""Mesures et apprentissage par pièce (sans dépendance à Home Assistant)."""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field

SLOPE_WINDOW_S = 900
EMA_ALPHA = 0.3


def _ema(old: float | None, new: float, alpha: float = EMA_ALPHA) -> float:
    return new if old is None else old + alpha * (new - old)


class SlopeEstimator:
    """Pente (°C/h) par moindres carrés sur les 15 dernières minutes."""

    def __init__(self, window_s: int = SLOPE_WINDOW_S) -> None:
        self.window_s = window_s
        self.points: deque[tuple[float, float]] = deque()

    def add(self, t: float, temp: float) -> None:
        self.points.append((t, temp))
        while self.points and t - self.points[0][0] > self.window_s:
            self.points.popleft()

    def slope_h(self) -> float:
        pts = self.points
        if len(pts) < 3 or pts[-1][0] - pts[0][0] < 240:
            return 0.0
        n = len(pts)
        mt = sum(p[0] for p in pts) / n
        mv = sum(p[1] for p in pts) / n
        den = sum((p[0] - mt) ** 2 for p in pts)
        if den == 0:
            return 0.0
        return sum((p[0] - mt) * (p[1] - mv) for p in pts) / den * 3600


@dataclass
class Learned:
    k_stop_h: float = 0.05
    k_start_h: float = 0.05
    heat_rate: float | None = None      # °C/h pendant la chauffe
    cool_rate: float | None = None      # °C/h au repos (valeur positive = perte)
    overshoot: float | None = None      # pic - cible après arrêt
    undershoot: float | None = None     # cible - creux après démarrage
    cycle_minutes: float | None = None


@dataclass
class Day:
    date: str = ""
    cycles: int = 0
    heating_s: float = 0.0
    total_s: float = 0.0
    in_band_s: float = 0.0
    abs_err_s: float = 0.0
    tmin: float | None = None
    tmax: float | None = None

    def summary(self) -> dict:
        tot = self.total_s or 1.0
        return {
            "date": self.date,
            "cycles": self.cycles,
            "chauffe_min": round(self.heating_s / 60),
            "taux_marche_pct": round(100 * self.heating_s / tot),
            "confort_pct": round(100 * self.in_band_s / tot),
            "ecart_moyen": round(self.abs_err_s / tot, 2),
            "t_min": self.tmin,
            "t_max": self.tmax,
        }


@dataclass
class _Watch:
    kind: str           # "after_stop" / "after_start"
    t0: float
    temp0: float
    slope0: float
    extreme: float
    t_extreme: float


@dataclass
class RoomStats:
    band: float = 0.5
    learned: Learned = field(default_factory=Learned)
    today: Day = field(default_factory=Day)
    yesterday: Day | None = None
    last_cycle: dict | None = None
    _last_t: float | None = None
    _heating: bool = False
    _cycle_start: tuple[float, float] | None = None   # (t, temp) au début de chauffe
    _idle_start: tuple[float, float] | None = None
    _watch: _Watch | None = None

    # ---- persistance ----
    def to_dict(self) -> dict:
        return {
            "learned": asdict(self.learned),
            "today": asdict(self.today),
            "yesterday": asdict(self.yesterday) if self.yesterday else None,
            "last_cycle": self.last_cycle,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> "RoomStats":
        st = cls()
        if not data:
            return st
        st.learned = Learned(**{k: v for k, v in (data.get("learned") or {}).items() if k in Learned.__dataclass_fields__})
        st.today = Day(**(data.get("today") or {}))
        if data.get("yesterday"):
            st.yesterday = Day(**data["yesterday"])
        st.last_cycle = data.get("last_cycle")
        return st

    # ---- événements ----
    def on_call_change(self, t: float, temp: float, slope: float, started: bool) -> None:
        """Le contrôleur vient de demander un démarrage (started) ou un arrêt."""
        kind = "after_start" if started else "after_stop"
        self._watch = _Watch(kind, t, temp, slope, temp, t)

    def tick(self, t: float, date: str, temp: float | None, target: float, heating: bool, label: str) -> None:
        if self.today.date != date:
            if self.today.date:
                self.yesterday = self.today
            self.today = Day(date=date)
        dt = 0.0 if self._last_t is None else max(0.0, min(t - self._last_t, 600))
        self._last_t = t
        if temp is None:
            return

        d = self.today
        d.total_s += dt
        err = abs(temp - target)
        d.abs_err_s += err * dt
        if err <= self.band:
            d.in_band_s += dt
        if heating:
            d.heating_s += dt
        d.tmin = temp if d.tmin is None else min(d.tmin, temp)
        d.tmax = temp if d.tmax is None else max(d.tmax, temp)

        # début / fin de chauffe réelle
        if heating and not self._heating:
            d.cycles += 1
            self._cycle_start = (t, temp)
            if self._idle_start and t - self._idle_start[0] > 600:
                loss = (self._idle_start[1] - temp) / ((t - self._idle_start[0]) / 3600)
                if loss > 0:
                    self.learned.cool_rate = round(_ema(self.learned.cool_rate, loss), 2)
        elif not heating and self._heating and self._cycle_start:
            t0, temp0 = self._cycle_start
            dur = t - t0
            if dur > 300:
                gain = (temp - temp0) / (dur / 3600)
                self.learned.heat_rate = round(_ema(self.learned.heat_rate, gain), 2)
                self.learned.cycle_minutes = round(_ema(self.learned.cycle_minutes, dur / 60), 1)
            self.last_cycle = {
                "fin": label,
                "duree_min": round(dur / 60),
                "t_debut": round(temp0, 1),
                "t_fin": round(temp, 1),
            }
            self._idle_start = (t, temp)
        self._heating = heating

        self._update_watch(t, temp, target)

    def _update_watch(self, t: float, temp: float, target: float) -> None:
        w = self._watch
        if w is None:
            return
        if w.kind == "after_stop":
            if temp > w.extreme:
                w.extreme, w.t_extreme = temp, t
            done = temp <= w.extreme - 0.3 or t - w.t0 > 1500
            if done:
                rise = w.extreme - w.temp0
                if w.slope0 > 0.5:
                    k = max(0.0, min(0.5, rise / w.slope0))
                    self.learned.k_stop_h = round(_ema(self.learned.k_stop_h, k), 3)
                self.learned.overshoot = round(_ema(self.learned.overshoot, w.extreme - target), 2)
                if self.last_cycle is not None:
                    self.last_cycle["pic"] = round(w.extreme, 1)
                self._watch = None
        else:
            if temp < w.extreme:
                w.extreme, w.t_extreme = temp, t
            done = temp >= w.extreme + 0.2 or t - w.t0 > 1500
            if done:
                drop = w.temp0 - w.extreme
                if w.slope0 < -0.3:
                    k = max(0.0, min(0.5, drop / -w.slope0))
                    self.learned.k_start_h = round(_ema(self.learned.k_start_h, k), 3)
                self.learned.undershoot = round(_ema(self.learned.undershoot, target - w.extreme), 2)
                self._watch = None

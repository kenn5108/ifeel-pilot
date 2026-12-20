"""Liaison entre Home Assistant et le contrôleur d'une pièce."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .analytics import RoomStats, SlopeEstimator
from .aux_ir import build_frame
from .const import (
    CONF_BAND_HIGH, CONF_BAND_LOW, CONF_CLIMATE, CONF_FALLBACK_TARGET, CONF_GROUP, CONF_KEEPALIVE,
    CONF_MIN_OFF, CONF_MIN_ON, CONF_NAME, CONF_PROFILE, CONF_REMOTE, CONF_ROOM_SENSOR, CONF_STAGGER,
    CONF_TARGET_SENSOR, CONF_WINDOW_SENSOR, DEFAULTS, DOMAIN, SAVE_EVERY_S, SENSOR_MAX_AGE_S,
    SIGNAL_UPDATE, TICK_SECONDS, FALLBACK_MAX_AGE_S,
)
from .controller import PROFILES, Decision, Inputs, RoomController, Settings

_LOGGER = logging.getLogger(__name__)


def _float(state) -> float | None:
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


class RoomPilot:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        cfg = {**DEFAULTS, **entry.data, **entry.options}
        self.cfg = cfg
        self.name: str = cfg[CONF_NAME]
        self.room_sensor: str = cfg[CONF_ROOM_SENSOR]
        self.climate: str = cfg[CONF_CLIMATE]
        self.remote: str = cfg[CONF_REMOTE]
        self.target_sensor: str | None = cfg.get(CONF_TARGET_SENSOR) or None
        self.window_sensor: str | None = cfg.get(CONF_WINDOW_SENSOR) or None
        self.group: str = cfg[CONF_GROUP]
        self.keepalive = int(cfg[CONF_KEEPALIVE])
        self.ctl = RoomController(Settings(
            band_low=float(cfg[CONF_BAND_LOW]),
            band_high=float(cfg[CONF_BAND_HIGH]),
            min_on_s=int(cfg[CONF_MIN_ON]) * 60,
            min_off_s=int(cfg[CONF_MIN_OFF]) * 60,
            stagger_s=int(cfg[CONF_STAGGER]) * 60,
        ))
        self.enabled = True
        self.profile: str = cfg[CONF_PROFILE]
        self.stats = RoomStats()
        self.slope = SlopeEstimator()
        self.decision: Decision | None = None
        self.room_temp: float | None = None
        self.target: float = float(cfg[CONF_FALLBACK_TARGET])
        self.target_source = "secours"
        self.last_sent: int | None = None
        self.last_sent_t = 0.0
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._unsubs: list = []
        self._last_save = 0.0
        self._lock = asyncio.Lock()
        self._last_good: tuple[float, float] | None = None  # (epoch, °C)

    # ------------------------------------------------------------------ cycle de vie
    async def async_start(self) -> None:
        data = await self._store.async_load() or {}
        self.stats = RoomStats.from_dict(data.get("stats"))
        self.enabled = data.get("enabled", True)
        if data.get("last_temp"):
            self._last_good = tuple(data["last_temp"])
        if data.get("profile") in PROFILES:
            self.profile = data["profile"]
        watched = [e for e in (self.room_sensor, self.climate, self.target_sensor, self.window_sensor) if e]
        self._unsubs.append(async_track_state_change_event(self.hass, watched, self._on_state))
        self._unsubs.append(async_track_time_interval(self.hass, self._on_tick, timedelta(seconds=TICK_SECONDS)))
        self._unsubs.append(self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._on_ha_stop))
        self.hass.async_create_task(self._run())

    async def async_stop(self) -> None:
        for u in self._unsubs:
            u()
        self._unsubs.clear()
        await self._save()

    async def _on_ha_stop(self, _event: Event) -> None:
        await self._save()

    async def _save(self) -> None:
        await self._store.async_save({"stats": self.stats.to_dict(), "enabled": self.enabled, "profile": self.profile,
                                     "last_temp": list(self._last_good) if self._last_good else None})
        self._last_save = time.time()

    # ------------------------------------------------------------------ commandes des entités
    async def async_set_enabled(self, value: bool) -> None:
        self.enabled = value
        if not value:
            self.ctl.calling = False
        await self._save()
        await self._run(force_send=True)

    async def async_set_profile(self, value: str) -> None:
        if value in PROFILES:
            self.profile = value
            await self._save()
            await self._run()

    # ------------------------------------------------------------------ boucle
    @callback
    def _on_state(self, event: Event) -> None:
        if event.data.get("entity_id") == self.room_sensor:
            v = _float(event.data.get("new_state"))
            if v is not None:
                self.slope.add(time.time(), v)
        self.hass.async_create_task(self._run())

    async def _on_tick(self, _now) -> None:
        await self._run()

    def _read_inputs(self, now: float) -> Inputs:
        hass = self.hass
        room = hass.states.get(self.room_sensor)
        temp = _float(room)
        if temp is not None and room is not None:
            seen = getattr(room, "last_reported", None) or room.last_updated
            if (dt_util.utcnow() - seen).total_seconds() > SENSOR_MAX_AGE_S or not 5 <= temp <= 35:
                temp = None
        if temp is not None:
            self._last_good = (now, temp)
            self.slope.add(now, temp)
        elif self._last_good and now - self._last_good[0] < FALLBACK_MAX_AGE_S:
            # sonde muette (ex. juste après un redémarrage) : dernière valeur connue
            temp = self._last_good[1]
        self.room_temp = temp

        target = None
        if self.target_sensor:
            target = _float(hass.states.get(self.target_sensor))
            if target is not None and not 10 <= target <= 28:
                target = None
        if target is None:
            self.target = float(self.cfg[CONF_FALLBACK_TARGET])
            self.target_source = "secours"
        else:
            self.target = target
            self.target_source = "RoomMind" if "roommind" in self.target_sensor else self.target_sensor

        clim = hass.states.get(self.climate)
        ready = False
        sp = 21
        action = None
        if clim is not None and clim.state == "heat":
            a = clim.attributes
            ready = a.get("preset_mode") in (None, "none") and a.get("swing_mode") in (None, "off")
            try:
                sp = int(a.get("temperature") or 21)
            except (TypeError, ValueError):
                ready = False
            action = a.get("hvac_action")
        win = hass.states.get(self.window_sensor) if self.window_sensor else None

        others = [t for (g, eid), t in hass.data[DOMAIN]["group_starts"].items()
                  if g == self.group and eid != self.entry.entry_id]
        return Inputs(
            now=now, room_temp=temp, target=self.target, split_setpoint=sp, hvac_action=action,
            ready=ready, enabled=self.enabled, window_open=bool(win and win.state == STATE_ON),
            slope_h=self.slope.slope_h(), k_stop_h=self.stats.learned.k_stop_h,
            k_start_h=self.stats.learned.k_start_h, profile=self.profile,
            last_group_start=max(others) if others else None,
        )

    async def _run(self, force_send: bool = False) -> None:
        async with self._lock:
            await self._run_locked(force_send)

    async def _run_locked(self, force_send: bool) -> None:
        now = time.time()
        inp = self._read_inputs(now)
        d = self.ctl.step(inp)
        self.decision = d
        if d.started or d.stopped:
            self.stats.on_call_change(now, inp.room_temp or 0.0, inp.slope_h, d.started)
            if d.started:
                self.hass.data[DOMAIN]["group_starts"][(self.group, self.entry.entry_id)] = now
            _LOGGER.debug("%s : %s (%s)", self.name, d.phase, d.reason)
        local = dt_util.now()
        self.stats.tick(now, local.date().isoformat(), inp.room_temp, self.target,
                        inp.hvac_action == "heating", local.strftime("%H:%M"))

        if d.ifeel is not None:
            due = force_send or d.ifeel != self.last_sent or now - self.last_sent_t >= self.keepalive
            remote = self.hass.states.get(self.remote)
            if due and remote is not None and remote.state == STATE_ON:
                fan = (self.hass.states.get(self.climate).attributes.get("fan_mode") or "auto")
                cmd = build_frame(inp.split_setpoint, d.ifeel, fan)
                try:
                    await self.hass.services.async_call(
                        "remote", "send_command", {"entity_id": self.remote, "command": cmd}, blocking=True)
                    self.last_sent, self.last_sent_t = d.ifeel, now
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("%s : envoi I-FEEL impossible : %s", self.name, err)

        if now - self._last_save > SAVE_EVERY_S:
            await self._save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE.format(self.entry.entry_id))

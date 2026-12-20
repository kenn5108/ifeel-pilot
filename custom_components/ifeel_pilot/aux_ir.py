"""Encodeur de trame IR AUX (YKR-T/121E) avec I-FEEL pour Broadlink.

La trame de base a été capturée sur la télécommande d'origine (mode chauffage).
Seuls quatre champs sont réécrits : consigne, ventilation (+ mute/turbo),
température I-FEEL et somme de contrôle. Chaque champ fait 8 bits, LSB d'abord,
codés dans la durée des impulsions (≈18 = 0, ≈55 = 1, unités Broadlink).
"""
from __future__ import annotations

import base64

BASE_FRAME: tuple[int, ...] = (
    38, 0, 216, 0, 0, 1, 32, 147, 20, 54, 20, 54, 19, 18, 19, 18, 19, 18, 18, 19,
    18, 55, 19, 55, 20, 54, 19, 55, 19, 55, 18, 56, 18, 19, 18, 55, 19, 55, 19, 18,
    19, 18, 19, 18, 19, 18, 18, 19, 18, 19, 18, 55, 19, 55, 19, 55, 19, 18, 19, 18,
    18, 19, 18, 19, 19, 17, 19, 18, 19, 56, 18, 18, 19, 18, 19, 18, 18, 19, 18, 19,
    18, 19, 18, 55, 19, 55, 19, 18, 19, 18, 19, 18, 18, 19, 19, 18, 18, 19, 19, 17,
    19, 18, 19, 18, 19, 55, 19, 18, 19, 18, 18, 56, 19, 17, 19, 18, 19, 18, 19, 55,
    19, 18, 19, 18, 19, 18, 18, 19, 18, 19, 18, 55, 19, 18, 19, 18, 19, 18, 19, 18,
    19, 18, 18, 19, 18, 19, 19, 17, 19, 18, 19, 18, 19, 18, 19, 18, 19, 18, 18, 19,
    18, 56, 18, 55, 19, 18, 19, 18, 20, 17, 19, 18, 19, 18, 18, 19, 18, 19, 18, 19,
    18, 18, 19, 18, 19, 18, 20, 54, 19, 55, 18, 56, 18, 55, 19, 18, 19, 55, 19, 18,
    19, 55, 19, 18, 18, 19, 18, 56, 18, 18, 19, 55, 19, 55, 19, 55, 19, 0, 13, 5,
)

# (index de la première impulsion « espace », nom du champ)
_FIELDS = ((25, "setpoint"), (73, "fan"), (89, "extra"), (121, "ifeel"), (201, "checksum"))

FAN_CODES = {"auto": 160, "low": 96, "medium": 64, "high": 32, "mute": 96, "turbo": 32}
SETPOINT_MIN, SETPOINT_MAX = 16, 32
IFEEL_MIN, IFEEL_MAX = 0, 50


def _write_byte(raw: list[int], start: int, value: int) -> None:
    for bit in range(8):
        i = start + 2 * bit
        one = (value >> bit) & 1 == 1
        if (raw[i] > 35) != one:
            raw[i] = 55 if one else 18


def build_frame(setpoint: int, ifeel_temp: int, fan_mode: str = "auto") -> str:
    """Renvoie la commande « b64:… » pour remote.send_command."""
    setpoint = max(SETPOINT_MIN, min(SETPOINT_MAX, int(setpoint)))
    ifeel_temp = max(IFEEL_MIN, min(IFEEL_MAX, int(ifeel_temp)))
    if fan_mode not in FAN_CODES:
        fan_mode = "auto"
    values = {
        "setpoint": (setpoint - 8) * 8 + 7,
        "fan": FAN_CODES[fan_mode],
        "extra": 128 if fan_mode == "mute" else (64 if fan_mode == "turbo" else 0),
        "ifeel": ifeel_temp + 10,
    }
    values["checksum"] = (-6 + sum(values.values())) % 256
    raw = list(BASE_FRAME)
    for start, name in _FIELDS:
        _write_byte(raw, start, values[name])
    return "b64:" + base64.b64encode(bytes(raw)).decode()

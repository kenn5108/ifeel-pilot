"""Constantes iFeel Pilot."""
DOMAIN = "ifeel_pilot"
PLATFORMS = ["sensor", "switch", "select"]

CONF_NAME = "name"
CONF_ROOM_SENSOR = "room_sensor"
CONF_CLIMATE = "climate"
CONF_REMOTE = "remote"
CONF_TARGET_SENSOR = "target_sensor"
CONF_FALLBACK_TARGET = "fallback_target"
CONF_WINDOW_SENSOR = "window_sensor"
CONF_GROUP = "group"

CONF_BAND_LOW = "band_low"
CONF_BAND_HIGH = "band_high"
CONF_MIN_ON = "min_on_min"
CONF_MIN_OFF = "min_off_min"
CONF_STAGGER = "stagger_min"
CONF_KEEPALIVE = "keepalive_s"
CONF_PROFILE = "profile"

DEFAULTS = {
    CONF_FALLBACK_TARGET: 20.0,
    CONF_GROUP: "groupe_exterieur",
    CONF_BAND_LOW: 0.4,
    CONF_BAND_HIGH: 0.3,
    CONF_MIN_ON: 15,
    CONF_MIN_OFF: 12,
    CONF_STAGGER: 4,
    CONF_KEEPALIVE: 180,
    CONF_PROFILE: "doux",
}

TICK_SECONDS = 30
SENSOR_MAX_AGE_S = 3600
SAVE_EVERY_S = 300
SIGNAL_UPDATE = "ifeel_pilot_update_{}"
FALLBACK_MAX_AGE_S = 1200

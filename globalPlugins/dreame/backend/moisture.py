"""Dreame wetness levels and packed room mop settings (upstream map.py)."""


def valid(value):
    return type(value) is int and 1 <= value <= 32


def room_level(raw):
    """Decode active wetness, rather than treating the raw water field as active."""
    if not isinstance(raw, list) or len(raw) < 6 or not valid(raw[1]) or type(raw[5]) is not int:
        return None
    packed = raw[5]
    if packed < 0 or packed > 0xFFF:
        return None
    water, effect = (packed >> 4) & 15, (packed >> 8) & 15
    if water == 0 and effect == 0:
        return raw[1]
    if effect == 0:
        active = water
    elif effect in (1, 2, 3):
        active = effect
    else:
        return None
    return {1: 5, 2: 16, 3: 27}.get(active)


def set_room_level(raw, level):
    """Switch to exact wetness while preserving the effective route and extra fields."""
    if not valid(level) or room_level(raw) is None:
        raise RuntimeError("Nie odczytano poprawnego nawilżenia pomieszczenia.")
    result = raw.copy()
    effect = (raw[5] >> 8) & 15
    route = (1 if effect == 2 else effect) if effect else raw[5] & 15
    # As in set_segment_wetness_level: clear the water/effect nibbles. When
    # converting an effect preset retain its effective cleaning route.
    result[1] = level
    result[5] = route
    return result

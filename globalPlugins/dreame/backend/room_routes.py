"""Effective room route in cleanset[5], coupled to legacy mop presets.

Tasshack map.py set_segment_cleaning_route / set_segment_wetness_level.
Changing a route converts an active legacy wetness preset to its exact level,
so clearing the effect nibble cannot silently change the amount of water.
"""
from .moisture import room_level, set_room_level


def room_route(raw):
    if room_level(raw) is None:
        return None
    effect = (raw[5] >> 8) & 15
    route = (1 if effect == 2 else effect) if effect else raw[5] & 15
    return route if route in (0, 1, 2, 3, 4) else None


def set_room_route(raw, route):
    current = room_route(raw)
    if type(route) is not int or route not in (1, 2, 3, 4) or current is None:
        raise RuntimeError('Nie odczytano poprawnego rodzaju przejazdu pomieszczenia.')
    if current == route:
        return raw.copy()
    result = set_room_level(raw, room_level(raw))
    result[5] = route
    return result

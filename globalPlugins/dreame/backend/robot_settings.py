"""Settings categories share Apply/OK; a failure never claims an atomic save."""
from . import station_settings, carpet_settings, floor_settings, extend_settings, accessories, voice_settings, more_settings
from . import station_maintenance


def read(cloud, model):
    try:
        station = station_settings.read(cloud, model)
    except Exception:
        station = {"values": {}, "durations": [], "duration_blocked": True,
                   "note": "Nie udało się odczytać ustawień stacji. Użyj Odczytaj ponownie."}
    try:
        carpet = carpet_settings.read(cloud, model)
    except Exception:
        carpet = carpet_settings.unavailable("Nie udało się odczytać ustawień dywanów. Użyj Odczytaj ponownie.")
    try:
        floor = floor_settings.read(cloud, model)
    except Exception:
        floor = floor_settings.unavailable("Nie udało się odczytać ustawień podłogi. Użyj Odczytaj ponownie.")
    try:
        extend = extend_settings.read(cloud, model)
    except Exception:
        extend = extend_settings.unavailable("Nie udało się odczytać ustawień SideReach i MopExtend. Użyj Odczytaj ponownie.")
    try:
        accessory_data = accessories.read(cloud, model)
    except Exception:
        accessory_data = accessories.unavailable("Nie udało się odczytać użycia akcesoriów. Użyj Odczytaj ponownie.")
    try:
        voice = voice_settings.read(cloud, model)
    except Exception:
        voice = voice_settings.unavailable("Nie udało się odczytać języka i głośności. Użyj Odczytaj ponownie.")
    try:
        more = more_settings.read(cloud, model)
    except Exception:
        more = more_settings.unavailable("Nie udało się odczytać Więcej funkcji. Użyj Odczytaj ponownie.")
    return {"more_settings": more, "voice_settings": voice, "accessories": accessory_data, "extend_settings": extend, "station_settings": station, "carpet_settings": carpet, "floor_settings": floor,
            "station_maintenance": station_maintenance.read(cloud, model),
            "message": "Odczytano dostępne ustawienia robota."}


def apply(cloud, model, changes, original):
    if (not isinstance(changes, dict) or not isinstance(original, dict)
            or set(changes) - {"station", "carpet", "floor", "extend", "voice", "more"}):
        raise RuntimeError("Niepoprawne ustawienia robota.")
    station_changes = changes.get("station", {})
    carpet_changes = changes.get("carpet", {})
    if not isinstance(station_changes, dict) or not isinstance(carpet_changes, dict):
        raise RuntimeError("Niepoprawne ustawienia robota.")
    floor_changes = changes.get("floor", {})
    if not isinstance(floor_changes, dict):
        raise RuntimeError("Niepoprawne ustawienia robota.")
    extend_changes = changes.get("extend", {})
    if not isinstance(extend_changes, dict):
        raise RuntimeError("Niepoprawne ustawienia robota.")
    voice_changes = changes.get("voice", {})
    if not isinstance(voice_changes, dict):
        raise RuntimeError("Niepoprawne ustawienia robota.")
    more_changes = changes.get("more", {})
    if not isinstance(more_changes, dict):
        raise RuntimeError("Niepoprawne ustawienia robota.")
    if more_changes:
        more_settings.prepare(cloud, model, more_changes, original.get("more", {}))
    if voice_changes:
        voice_settings.prepare(cloud, model, voice_changes, original.get("voice", {}))
    if extend_changes:
        extend_settings.prepare(cloud, model, extend_changes, original.get("extend", {}))
    if floor_changes:
        floor_settings.prepare(cloud, model, floor_changes, original.get("floor", {}))
    if carpet_changes:
        carpet_settings.prepare(cloud, model, carpet_changes, original.get("carpet", {}))
        if floor_changes.get("auto_mount") == 0:
            strategy = carpet_changes.get("strategy", original.get("carpet", {}).get("strategy"))
            if strategy == 3:
                raise RuntimeError("Nie można wyłączyć automatycznej obsługi mopów i jednocześnie zapisać "
                                   "czyszczenia dywanów ze zdejmowaniem mopów. Wybierz inny sposób traktowania dywanów.")
    result = {}
    try:
        if station_changes:
            result.update(station_settings.apply(cloud, model, station_changes, original.get("station", {})))
        if carpet_changes:
            result.update(carpet_settings.apply(cloud, model, carpet_changes, original.get("carpet", {})))
        if floor_changes:
            result.update(floor_settings.apply(cloud, model, floor_changes, original.get("floor", {})))
        if extend_changes:
            result.update(extend_settings.apply(cloud, model, extend_changes, original.get("extend", {})))
        # Both panels show the same mop setting, including implicit mounting changes.
        if floor_changes or carpet_changes:
            result["floor_settings"] = floor_settings.read(cloud, model)
            result["carpet_settings"] = carpet_settings.read(cloud, model)
        if more_changes:
            result.update(more_settings.apply(cloud, model, more_changes, original.get("more", {})))
        if voice_changes:
            result.update(voice_settings.apply(cloud, model, voice_changes, original.get("voice", {})))
    except Exception:
        raise RuntimeError("Nie potwierdzono całego zapisu ustawień robota. Część ustawień mogła zostać zmieniona. "
                           "Użyj Odczytaj ponownie.") from None
    result["message"] = "Zapisano i sprawdzono zmienione ustawienia robota."
    if result.get("voice_warning"):
        result["message"] += " " + result["voice_warning"]
    return result

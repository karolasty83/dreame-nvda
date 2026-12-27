"""Shared dock settings; never starts a dock operation.

Mappings: Tasshack/dreame-vacuum f5b8472b8e2e4bb3dff7bc2a81a5fd594eca9585.
The wash return threshold occupies only bits 8..15 of CLEANING_MODE.
"""
import json
import time
from .model_features import L10S_ULTRA, filter_values

FIELDS = {"drying_time": (4, 40), "auto_detergent": (4, 37),
          "switches": (4, 50), "silent_drying": (28, 27),
          "empty_mode": (15, 1), "auto_wash": (4, 34), "wash_level": (4, 46),
          "smart_washing": (28, 22), "temperature": (28, 8),
          "packed_mode": (4, 23), "wetness": (28, 1)}
SWITCHES = {"auto_drying": "AutoDry", "rewashing": "SmartAutoWash", "wash_frequency": "BackWashType"}
LABELS = {"auto_drying": "Automatyczne suszenie mopów", "auto_detergent": "Automatyczne dozowanie detergentu",
          "drying_time": "Czas suszenia", "empty_mode": "Automatyczne opróżnianie", "auto_wash": "Autopranie",
          "wash_level": "Tryb prania", "smart_washing": "Inteligentne pranie", "temperature": "Temperatura prania",
          "rewashing": "Ponowne pranie", "wash_frequency": "Częstotliwość powrotów", "wash_threshold": "Próg powrotu"}
ALLOWED = {"drying_time": (2, 3, 4), "auto_drying": (0, 1), "auto_detergent": (0, 1),
           "empty_mode": (0, 1, 2, 3), "auto_wash": (0, 1), "wash_level": (0, 1, 2),
           "smart_washing": (0, 1), "temperature": (0, 1, 2, 3), "rewashing": (0, 1, 2),
           "wash_frequency": (1, 2, 3), "wash_threshold": tuple(range(256))}
# X40 Ultra and L40 Ultra model identifiers. L40 variants are listed by the
# upstream Dreame Vacuum device database; settings are still filtered against
# values actually returned by the robot before they are shown or saved.
SUPPORTED_MODELS = {
    L10S_ULTRA,
    "dreame.vacuum.r2449k",
    "dreame.vacuum.r2465a",
    "dreame.vacuum.r2492a",
    "dreame.vacuum.r2492b",
    "dreame.vacuum.r2492j",
    "dreame.vacuum.r2579a",
}


def _firmware(cloud):
    try:
        info = cloud.get_device_info()
    except Exception:
        return None
    if isinstance(info, dict):
        version = info.get("ver")
        if isinstance(version, str) and version.rsplit("_", 1)[-1].isdecimal():
            return int(version.rsplit("_", 1)[-1])
    return None


def read(cloud, model):
    if model not in SUPPORTED_MODELS:
        return {"values": {}, "durations": [], "duration_blocked": True, "washing_blocked": True,
                "wash_limits": {}, "note": "Ustawienia stacji nie zostały jeszcze udostępnione dla tego modelu."}
    response = []
    pairs = list(FIELDS.values())
    for offset in range(0, len(pairs), 10):
        batch = cloud.send("get_properties", [
            {"did": str(cloud.device_id), "siid": service, "piid": prop}
            for service, prop in pairs[offset:offset + 10]], retry_count=0)
        if not isinstance(batch, list):
            raise RuntimeError("Nie udało się odczytać ustawień stacji.")
        response.extend(batch)
    pairs = {(item.get("siid"), item.get("piid")): item.get("value") for item in response
             if isinstance(item, dict) and item.get("code") == 0}
    raw = {key: pairs.get(pair) for key, pair in FIELDS.items()}
    try:
        switches = json.loads(raw["switches"]) if isinstance(raw["switches"], str) else raw["switches"]
        switches = {item["k"]: item["v"] for item in switches if isinstance(item, dict)
                    and isinstance(item.get("k"), str) and "v" in item} if isinstance(switches, list) else {}
    except (ValueError, TypeError):
        switches = {}
    firmware = _firmware(cloud)
    values = {}
    for key, allowed in ALLOWED.items():
        value = switches.get(SWITCHES[key]) if key in SWITCHES else raw.get(key)
        if key == "smart_washing" and (firmware is None or firmware < 1377):
            continue
        if type(value) is int and value in allowed:
            values[key] = value
    packed = raw["packed_mode"]
    if type(packed) is int and packed >= 0 and "wash_frequency" in values:
        values["wash_threshold"] = (packed >> 8) & 255
        if values["wash_threshold"] == 0:
            values["wash_frequency"] = 3
    wetness = raw["wetness"]
    # Neither enabled model declares SMALL_WATER_TANK or custom limit capabilities.
    limits = {"1": [10, 20 if wetness > 26 else 35], "2": [10, 20 if wetness > 26 else 50]} if (
        type(wetness) is int and 1 <= wetness <= 32) else {}
    if not limits:
        values.pop("wash_frequency", None)
        values.pop("wash_threshold", None)
    blocked = raw["silent_drying"] != 0 or switches.get("SmartDrying") != 0
    washing_blocked = switches.get("SuperWash") != 0
    if model == L10S_ULTRA:
        # L10s encodes the return area in the same middle byte, without BackWashType.
        if type(packed) is int and packed >= 0:
            threshold = (packed >> 8) & 255
            if threshold == 0 or 10 <= threshold <= 30:
                values.update(wash_frequency=1 if threshold else 3, wash_threshold=threshold)
        limits = {'1': [10, 30]}
        values = filter_values(model, 'station', values)
        if values.get('empty_mode') not in (0, 1):
            values.pop('empty_mode', None)
        blocked = False  # No silent-drying or smart-drying capability on this model.
        washing_blocked = False  # No Ultra/Smart mop washing on L10s.
    notes = ["Zastosuj i OK zapisują zmienione ustawienia w robocie.",
             "Odczytaj ponownie przywraca w formularzu wartości z robota.",
             "Ponowne pranie dotyczy trybów CleanGenius."]
    if blocked:
        notes.append("Czas suszenia niedostępny: aktywny tryb inteligentny/cichy lub brak danych o tym trybie.")
    if washing_blocked:
        notes.append("Ręczne ustawienia prania niedostępne: aktywne Ultra mycie lub brak odczytu tego trybu.")
    missing = [label for key, label in LABELS.items() if key not in values]
    if missing:
        notes.append("Brak obsługi lub poprawnego odczytu: " + ", ".join(missing) + ".")
    return {"values": values, "durations": [2, 3, 4], "duration_blocked": blocked,
            "manual_washing_without_smart": model == L10S_ULTRA,
            "empty_options": [(0, 'Wyłączone'), (1, 'Włączone')] if model == L10S_ULTRA else None,
            "frequency_options": [(1, 'Według powierzchni'), (3, 'Po każdym pomieszczeniu')] if model == L10S_ULTRA else None,
            "washing_blocked": washing_blocked, "wash_limits": limits,
            "firmware": firmware, "note": "\n".join(notes), "_packed_mode": packed}


def apply(cloud, model, changes, original):
    if not isinstance(changes, dict) or not isinstance(original, dict):
        raise RuntimeError("Niepoprawne ustawienia stacji.")
    for key, value in changes.items():
        if key not in ALLOWED or type(value) is not int or value not in ALLOWED[key]:
            raise RuntimeError("Niepoprawna wartość ustawienia stacji.")
    if model == L10S_ULTRA and (set(filter_values(model, 'station', changes)) != set(changes)
            or changes.get('empty_mode', 0) not in (0, 1)
            or changes.get('wash_frequency', 1) not in (1, 3)):
        raise RuntimeError('To ustawienie stacji nie jest obsługiwane przez L10s Ultra.')
    current = read(cloud, model)
    values = current["values"]
    for key, value in changes.items():
        if key not in values or key not in original:
            raise RuntimeError("Ustawienie niedostępne. Odczytaj ponownie ustawienia stacji.")
        if values[key] not in (original[key], value):
            raise RuntimeError("Ustawienia zmieniły się poza tym oknem. Odczytaj je ponownie przed zapisem.")
    final = dict(values, **changes)
    dependencies = set()
    if "drying_time" in changes:
        dependencies.add("auto_drying")
        if current["duration_blocked"] or final.get("auto_drying") != 1:
            raise RuntimeError("Czas można zmienić przy włączonym automatycznym suszeniu i bez trybu inteligentnego/cichego.")
    wash_keys = {"wash_frequency", "wash_threshold", "wash_level", "smart_washing", "temperature"}
    if changes.keys() & wash_keys:
        dependencies.add("auto_wash")
        if final.get("auto_wash") != 1:
            raise RuntimeError("Włącz autopranie przed zmianą jego parametrów.")
    if changes.keys() & {"wash_level", "temperature", "smart_washing"}:
        if current.get("washing_blocked", True):
            raise RuntimeError("Nie można zmienić ustawień prania w aktywnym lub nieznanym trybie Ultra mycia.")
    if changes.keys() & {"wash_level", "temperature"} and model != L10S_ULTRA:
        dependencies.add("smart_washing")
        if final.get("smart_washing") != 0:
            raise RuntimeError("Wyłącz inteligentne pranie przed wyborem ręcznego trybu lub temperatury.")
    if changes.keys() & {"wash_frequency", "wash_threshold"}:
        dependencies.update(("wash_frequency", "wash_threshold"))
        frequency, threshold = final.get("wash_frequency"), final.get("wash_threshold")
        bounds = current.get("wash_limits", {}).get(str(frequency))
        if frequency == 3:
            if threshold != 0:
                raise RuntimeError("Powrót według pomieszczeń wymaga progu 0.")
        elif bounds is None or type(threshold) is not int or not bounds[0] <= threshold <= bounds[1]:
            raise RuntimeError("Próg powrotu poza dostępnym zakresem. Odczytaj ponownie ustawienia stacji.")
    for key in dependencies - changes.keys():
        if key not in original or original[key] != values.get(key):
            raise RuntimeError("Powiązane ustawienie zmieniło się. Odczytaj ponownie ustawienia stacji.")
    failure = "Nie udało się zapisać ustawień."
    try:
        for key in ("auto_wash", "smart_washing", "empty_mode", "auto_detergent", "wash_frequency",
                    "wash_threshold", "wash_level", "temperature", "rewashing", "auto_drying", "drying_time"):
            if key not in changes or values.get(key) == changes[key]:
                continue
            if model == L10S_ULTRA and key == 'wash_frequency':
                continue  # Encoded solely by wash_threshold, not the X40 auto-switch key.
            failure = "Brak potwierdzenia zapisu: " + LABELS[key] + "."
            if key == "wash_threshold":
                # Re-read to preserve mode/water flags changed by another client during save.
                fresh = read(cloud, model)
                if (fresh["values"].get("wash_threshold") != values[key]
                        or fresh["values"].get("wash_frequency") not in (values["wash_frequency"], final["wash_frequency"])):
                    raise RuntimeError()
                packed = fresh["_packed_mode"]
                service, prop, value = 4, 23, (packed & ~(255 << 8)) | (changes[key] << 8)
            elif key in SWITCHES:
                service, prop = FIELDS["switches"]
                value = json.dumps({"k": SWITCHES[key], "v": changes[key]}, separators=(",", ":"))
            else:
                service, prop = FIELDS[key]
                value = changes[key]
            result = cloud.send("set_properties", [{"did": str(cloud.device_id), "siid": service,
                                 "piid": prop, "value": value}], retry_count=0)
            if (not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict)
                    or result[0].get("code") != 0):
                raise RuntimeError()
        failure = "Odczyt nie potwierdził wszystkich wybranych wartości."
        confirmed = None
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            confirmed = read(cloud, model)
            if all(confirmed["values"].get(key) == value for key, value in changes.items()):
                break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError("Nie potwierdzono całego zapisu. Część ustawień mogła zostać zmieniona. "
                           "Użyj Odczytaj ponownie. " + failure) from None
    return {"station_settings": confirmed, "message": "Zapisano i sprawdzono ustawienia stacji." if changes else "Ustawienia nie wymagały zmian."}

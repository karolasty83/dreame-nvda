"""Carpet preferences using shared MIoT values returned by the device."""
import json
import time
from .station_settings import _firmware
from .model_features import SETTINGS_MODELS, L10S_ULTRA, filter_values
from .model_support import IDLE_STATES
from .errors import normalize_errors

FIELDS = {"policy": (4, 36), "recognition": (4, 33), "boost": (4, 12),
          "carpets_first": (28, 2), "side_brush": (28, 29), "switches": (4, 50),
          "auto_mount": (4, 45), "task": (4, 7), "error": (2, 2), "state": (2, 1)}
STRATEGIES = {
    1: ("Unikaj dywanów", "Robot będzie omijać dywany podczas sprzątania."),
    2: ("Dostosuj czyszczenie do dywanu", "Robot rozpoznaje dywany i dostosowuje ich odkurzanie. To ustawienie adaptacji; nie oznacza mopowania dywanu."),
    3: ("Zdejmuj mopy przed czyszczeniem dywanów", "Robot może wrócić do stacji, aby zostawić mopy. Wybór włącza też automatyczne zakładanie i zdejmowanie mopów."),
    5: ("Odkurzaj i mopuj dywan lub matę", "Pozwala również mopować powierzchnię dywanu lub maty. Wybierz dla powierzchni przeznaczonych do czyszczenia na mokro."),
    6: ("Ignoruj dywany", "Robot nie traktuje wykrytej powierzchni jako dywanu. Opcja dla braku dywanów albo mat, które mogą być mopowane."),
}
LABELS = {"strategy": "Sposób traktowania dywanów", "boost": "Wspomaganie dywanowe",
          "carpets_first": "Najpierw czyść dywany", "intensive": "Intensywne czyszczenie dywanów",
          "side_brush": "Obrót szczotki bocznej na dywanie"}


def unavailable(note):
    return {"values": {}, "options": [], "editable": False, "note": note}


def read(cloud, model):
    if model not in SETTINGS_MODELS:
        return unavailable("Ustawienia dywanów nie zostały jeszcze udostępnione dla tego modelu.")
    response = cloud.send("get_properties", [{"did": str(cloud.device_id), "siid": s, "piid": p}
                                            for s, p in FIELDS.values()], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError("Nie udało się odczytać ustawień dywanów.")
    pairs = {(item.get("siid"), item.get("piid")): item.get("value") for item in response
             if isinstance(item, dict) and item.get("code") == 0}
    raw = normalize_errors({key: pairs.get(pair) for key, pair in FIELDS.items()}, model)
    try:
        switches = json.loads(raw["switches"]) if isinstance(raw["switches"], str) else raw["switches"]
        raw["intensive"] = next((x.get("v") for x in switches if isinstance(x, dict)
                                  and x.get("k") == "CarpetFineClean"), None) if isinstance(switches, list) else None
    except (ValueError, TypeError):
        raw["intensive"] = None
    values = {}
    policy, recognition = raw["policy"], raw["recognition"]
    if type(policy) is int and policy in STRATEGIES and type(recognition) is int and recognition in (0, 1, 3):
        if recognition != 1:
            values["strategy"] = 6
        elif policy == 6 or (policy == 3 and raw["auto_mount"] == 0):
            values["strategy"] = 2
        elif policy != 3 or raw["auto_mount"] == 1:
            values["strategy"] = policy
    for key in ("boost", "carpets_first", "intensive", "side_brush"):
        value = raw[key]
        if type(value) is int and value in (0, 1):
            values[key] = 1 if key == "boost" and recognition == 3 else value
    firmware = _firmware(cloud)
    if firmware is None or firmware < 1661:
        values.pop("side_brush", None)
    options = [{"id": code, "label": label, "description": description}
               for code, (label, description) in STRATEGIES.items()
               if code != 3 or (type(raw["auto_mount"]) is int and raw["auto_mount"] in (0, 1))]
    if model == L10S_ULTRA:
        values = filter_values(model, 'carpet', values)
        options = [item for item in options if item['id'] in (1, 2)]
    editable = (type(raw["task"]) is int and raw["task"] == 0 and type(raw["error"]) is int
                and raw["error"] == 0 and type(raw["state"]) is int and raw["state"] in IDLE_STATES)
    notes = ["Zastosuj i OK zapisują ustawienia w robocie. Odczytaj ponownie porzuca niezapisane zmiany.",
             "Przy unikaniu lub ignorowaniu dywanów dodatkowe metody są nieaktywne; ich zapisane preferencje pozostają zachowane.",
             "Ignoruj zmienia rozpoznawanie dywanów. Dostosowanie nie jest tym samym co odkurzanie i mopowanie dywanu."]
    if recognition == 3:
        notes.append("Wspomaganie jest zapamiętane jako włączone, ale nie działa przy ignorowaniu dywanów.")
    if not editable:
        notes.append("Edycja niedostępna: robot ma zadanie, zgłasza błąd lub nie odczytano jego gotowości. Odczytaj ponownie po zakończeniu zadania.")
    missing = [label for key, label in LABELS.items() if key not in values]
    if missing:
        notes.append("Brak obsługi lub poprawnego odczytu: " + ", ".join(missing) + ".")
    return {"values": values, "options": options, "editable": editable, "note": "\n".join(notes), "_raw": raw}


def prepare(cloud, model, changes, original):
    if not isinstance(changes, dict) or not isinstance(original, dict):
        raise RuntimeError("Niepoprawne ustawienia dywanów.")
    for key, value in changes.items():
        if key not in LABELS or type(value) is not int or value not in (STRATEGIES if key == "strategy" else (0, 1)):
            raise RuntimeError("Niepoprawna wartość ustawienia dywanów.")
    current = read(cloud, model)
    values = current["values"]
    if changes and not current["editable"]:
        raise RuntimeError("Robot nie jest gotowy do zmiany ustawień dywanów. Odczytaj ponownie po zakończeniu zadania.")
    for key, value in changes.items():
        if key not in values or key not in original:
            raise RuntimeError("Ustawienie dywanów niedostępne. Odczytaj ponownie.")
        if values[key] not in (original[key], value):
            raise RuntimeError("Ustawienia dywanów zmieniły się poza oknem. Odczytaj ponownie.")
    final = dict(values, **changes)
    strategy = final.get("strategy")
    if strategy not in {item["id"] for item in current["options"]}:
        raise RuntimeError("Nie odczytano obsługi wybranego sposobu traktowania dywanu.")
    if changes.keys() - {"strategy"}:
        if strategy in (1, 6):
            raise RuntimeError("Dodatkowe metody są niedostępne przy unikaniu lub ignorowaniu dywanów.")
        if "strategy" not in changes and original.get("strategy") != values.get("strategy"):
            raise RuntimeError("Sposób traktowania dywanów zmienił się. Odczytaj ponownie.")
    if "strategy" in changes and "boost" not in changes and original.get("boost") != values.get("boost"):
        raise RuntimeError("Wspomaganie dywanowe zmieniło się. Odczytaj ponownie.")
    raw = dict(current.get("_raw", {}))
    operations = []
    def put(key, value):
        if raw.get(key) != value:
            operations.append((key, value))
            raw[key] = value
    if "strategy" in changes and values.get("strategy") != strategy:
        if strategy == 6:
            if "boost" not in values:
                raise RuntimeError("Nie odczytano wspomagania dywanowego. Odczytaj ponownie.")
            put("boost", 0)
            put("recognition", 3 if values["boost"] else 0)
        else:
            put("recognition", 1)
            if strategy == 3:
                put("auto_mount", 1)
            put("policy", strategy)
            if "boost" in values:
                put("boost", final["boost"])
    for key in ("boost", "carpets_first", "intensive", "side_brush"):
        if key in changes:
            put(key, changes[key])
    return current, final, operations


def apply(cloud, model, changes, original):
    current, final, operations = prepare(cloud, model, changes, original)
    failure = "Nie udało się zapisać ustawień dywanów."
    try:
        for key, value in operations:
            failure = "Brak potwierdzenia zapisu: " + LABELS.get(key, "rozpoznawanie dywanów lub obsługa mopów") + "."
            service, prop = FIELDS["switches" if key == "intensive" else key]
            payload = json.dumps({"k": "CarpetFineClean", "v": value}, separators=(",", ":")) if key == "intensive" else value
            result = cloud.send("set_properties", [{"did": str(cloud.device_id), "siid": service,
                                "piid": prop, "value": payload}], retry_count=0)
            if (not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict)
                    or result[0].get("code") != 0 or result[0].get("siid") != service or result[0].get("piid") != prop):
                raise RuntimeError()
        failure = "Odczyt nie potwierdził wybranych ustawień dywanów."
        expected = dict(changes)
        if "strategy" in changes and "boost" in final:
            expected["boost"] = final["boost"]
        expected["strategy"] = final["strategy"]
        confirmed = current
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            confirmed = read(cloud, model)
            if all(confirmed["values"].get(key) == value for key, value in expected.items()):
                break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError("Nie potwierdzono całego zapisu. Część ustawień mogła zostać zmieniona. "
                           "Użyj Odczytaj ponownie. " + failure) from None
    return {"carpet_settings": confirmed, "message": "Zapisano i sprawdzono ustawienia dywanów."}

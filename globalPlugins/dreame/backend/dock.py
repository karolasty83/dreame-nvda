"""Dock status and explicit mop operations using the pinned Dreame mappings."""
from datetime import datetime
from .errors import normalize_errors
from .model_support import X40_MASTER

FIELDS = {"clean_water": (27, 1), "dirty_water": (27, 2), "dust_bag": (27, 3),
          "detergent": (27, 4), "detergent_left": (20, 1), "auto_detergent": (4, 37),
          "base_state": (4, 25), "robot_state": (2, 1), "task": (4, 7),
          "error": (2, 2), "charging": (3, 2), "auto_water": (4, 51)}
BASE_STATES = {0: "Bezczynna", 1: "Pranie mopów", 2: "Suszenie mopów", 3: "Powrót do prania mopów",
               4: "Pranie mopów wstrzymane", 5: "Pranie i uzupełnianie wody", 6: "Uzupełnianie wody",
               7: "Powrót do stacji po mopy"}
STATUS = {
    "clean_water": {0: "Zbiornik zamontowany; brak zgłoszenia niskiego poziomu",
                    1: "Zbiornik wyjęty", 2: "Niski poziom — uzupełnij zbiornik", 3: "Sprawdzanie poziomu"},
    "dirty_water": {0: "Zbiornik zamontowany", 1: "Zbiornik wyjęty lub pełny"},
    "dust_bag": {0: "Zamontowany", 1: "Niezamontowany", 2: "Wymaga sprawdzenia"},
    "detergent": {0: "Zasobnik zamontowany; brak zgłoszenia niskiego poziomu",
                  1: "Nieaktywny / wyłączony", 2: "Niski poziom detergentu"},
    "auto_detergent": {0: "Wyłączone", 1: "Włączone"},
}


def read_values(cloud):
    response = cloud.send("get_properties", [
        {"did": str(cloud.device_id), "siid": service, "piid": prop}
        for service, prop in FIELDS.values()], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError("Nie udało się odczytać stanu stacji dokującej.")
    values = {(item.get("siid"), item.get("piid")): item.get("value") for item in response
              if isinstance(item, dict) and item.get("code") == 0 and item.get("value") is not None
              and (item.get("siid"), item.get("piid")) in FIELDS.values()}
    if not values:
        raise RuntimeError("Robot nie udostępnił danych stacji. Spróbuj odświeżyć stan później.")
    return normalize_errors({key: values.get(pair) for key, pair in FIELDS.items()},
                            getattr(cloud, '_model', None))


def mains_water(values, model):
    # Master is designed for mains supply. Other models can report an optional
    # hookup kit through AUTO_WATER_REFILLING (4.51), as in upstream device.py.
    # This describes the supply arrangement, not measured water flow.
    return model == X40_MASTER or (type(values.get("auto_water")) is int and values["auto_water"] == 1)


def read_status(cloud):
    values = read_values(cloud)

    def state(key):
        value = values.get(key)
        if value is None or value == -1:
            return "Brak danych z robota"
        if type(value) is not int:
            return "Nierozpoznany stan"
        return STATUS[key].get(value, "Nierozpoznany stan")

    base = values.get("base_state")
    process = BASE_STATES.get(base, "Brak danych z robota") if type(base) is int else "Brak danych z robota"
    clean_water = state("clean_water")
    if mains_water(values, getattr(cloud, '_model', None)):
        raw = values.get("clean_water")
        clean_water = "Zasilanie z instalacji"
        if type(raw) is not int or raw not in (0, 3):
            warning = ({1: "Robot zgłasza niewykryty zbiornik w układzie czystej wody",
                        2: "Robot zgłasza niski poziom czystej wody"}.get(raw, state("clean_water"))
                       if type(raw) is int else state("clean_water"))
            clean_water += "; " + warning
    lines = ["Czynność stacji: " + process,
             "Czysta woda: " + clean_water, "Brudna woda: " + state("dirty_water"),
             "Detergent: " + state("detergent")]
    remaining = values.get("detergent_left")
    if type(remaining) in (int, float) and 0 <= remaining <= 100:
        lines.append(f"Wskaźnik zapasu detergentu: {remaining:g} procent (szacunek robota)")
    else:
        lines.append("Zapas detergentu: robot nie udostępnia wartości liczbowej")
    lines.extend(["Automatyczne dozowanie detergentu: " + state("auto_detergent"),
                  "Worek na kurz: " + state("dust_bag"),
                  "Robot nie podaje ilości czystej ani brudnej wody w litrach lub procentach."])
    return {"read_at": datetime.now().strftime("%H:%M:%S"), "lines": lines}


def perform(cloud, operation):
    if operation not in ("start_drying", "stop_drying", "wash_mops"):
        raise RuntimeError("Nieznane polecenie stacji.")
    values = read_values(cloud)
    base = values["base_state"]
    if type(base) is not int or base not in BASE_STATES:
        raise RuntimeError("Nie udało się odczytać czynności stacji. Odśwież stan przed wysłaniem polecenia.")
    if operation == "stop_drying":
        if base != 2:
            raise RuntimeError("Suszenie mopów nie jest obecnie uruchomione.")
        parameter, message = "3,0", "Stacja potwierdziła polecenie zatrzymania suszenia mopów."
    else:
        if operation == "start_drying" and base == 2:
            raise RuntimeError("Mopy już się suszą. Użyj przycisku Zatrzymaj suszenie, aby je wyłączyć.")
        if operation == "wash_mops" and base in (1, 5):
            raise RuntimeError("Pranie mopów już trwa.")
        allowed = (0,) if operation == "start_drying" else (0, 2, 4)
        if base not in allowed:
            raise RuntimeError("Stacja wykonuje inną czynność. Odśwież stan i zaczekaj na jej zakończenie.")
        if operation == "wash_mops":
            if values["clean_water"] == 1:
                if mains_water(values, getattr(cloud, '_model', None)):
                    raise RuntimeError("Robot zgłasza niewykryty zbiornik w układzie czystej wody. Sprawdź stację przed praniem mopów.")
                raise RuntimeError("Włóż zbiornik czystej wody przed praniem mopów.")
            if values["clean_water"] == 2:
                if mains_water(values, getattr(cloud, '_model', None)):
                    raise RuntimeError("Robot zgłasza niski poziom czystej wody. Sprawdź dopływ wody do stacji przed praniem mopów.")
                raise RuntimeError("Uzupełnij czystą wodę przed praniem mopów.")
            if values["dirty_water"] == 1:
                raise RuntimeError("Opróżnij i zamontuj zbiornik brudnej wody przed praniem mopów.")
        if values["error"] != 0:
            raise RuntimeError("Robot zgłasza błąd lub nie udostępnił informacji o błędach. Odczytaj stan robota.")
        # A paused wash is resumed explicitly. Do not interrupt another cleaning task.
        if base != 4 and (values["task"] != 0 or values["robot_state"] not in (0, 2, 6, 8, 13)):
            raise RuntimeError("Robot ma aktywne zadanie lub nie jest gotowy. Najpierw zakończ zadanie.")
        if operation == "start_drying":
            if values["charging"] not in (1, 3) and values["robot_state"] not in (6, 13):
                raise RuntimeError("Suszenie można uruchomić, gdy robot jest w stacji.")
            parameter, message = "3,1", "Stacja potwierdziła polecenie suszenia mopów."
        else:
            parameter = "1,1" if base == 4 else "2,1"
            message = ("Stacja potwierdziła wznowienie prania mopów." if base == 4
                       else "Robot potwierdził polecenie prania mopów. Jeśli jest poza stacją, wróci do niej.")
    # START_WASHING is the shared station action. Start/stop drying are distinct parameters.
    response = cloud.send("action", {"did": str(cloud.device_id), "siid": 4, "aiid": 4,
                                     "in": [{"piid": 10, "value": parameter}]}, retry_count=0)
    if not isinstance(response, dict) or response.get("code") != 0:
        raise RuntimeError("Brak potwierdzenia polecenia stacji. Odśwież stan przed ponowieniem. "
                           "Polecenie nie zostało powtórzone automatycznie.")
    result = {"message": message}
    try:
        result["dock"] = read_status(cloud)
    except Exception:
        result["message"] += " Nie udało się odczytać nowego stanu; użyj Odśwież stan."
    return result

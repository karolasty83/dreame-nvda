"""Per-room settings using the model's map format and preserved cleanset fields.

Pinned upstream: map.py cleanset(), device.py set_cleanset/clean_segment.
REQUEST_MAP only requests an I frame; it does not start cleaning.
"""
import json
import time
from pathlib import Path
from .moisture import valid as valid_wetness, room_level, set_room_level
from .model_support import COMMON_SETTINGS_MODELS
from .room_routes import room_route, set_room_route

# Robot acknowledgement precedes publication of the updated map file.
READBACK_DELAYS = (0, 1, 2, 3, 4, 5)


class ReadbackError(RuntimeError):
    """Only locally constructed messages, safe to show without server payloads."""


def describe_difference(actual, expected):
    if actual is None:
        return "Robot nie udostępnił aktualnych danych mapy."
    if set(actual) != set(expected):
        return "Odczytana lista ustawień pomieszczeń różni się od zapisanej."
    labels = {0: "siła ssania", 1: "woda", 2: "liczba cykli", 4: "rodzaj sprzątania"}
    differences = []
    for key, item in expected.items():
        fields = [labels[index] for index in labels if actual[key][index] != item[index]]
        if actual[key][5:] != item[5:]:
            fields.append("ustawienia przejazdu lub mopa")
        if fields:
            differences.append("Pomieszczenie " + key + ": " + ", ".join(fields))
    return "Odczyt nie potwierdził zmian. " + "; ".join(differences[:3]) + "."


def verify_settings(cloud, snapshot, expected):
    latest = None
    for delay in READBACK_DELAYS:
        if delay:
            time.sleep(delay)
        try:
            latest = read(cloud, snapshot)
        except Exception:
            # A temporary map/file read failure does not repeat a write.
            continue
        if same_settings(latest, expected):
            return latest
    raise ReadbackError(describe_difference(latest, expected))


def verify_enabled(cloud):
    from . import cleaning
    for delay in READBACK_DELAYS:
        if delay:
            time.sleep(delay)
        values = cleaning.read_values(cloud)
        cleaning.ensure_idle(values)
        auto = cleaning.auto_settings(values["auto"])
        if values["customized"] == 1 and auto.get("SmartHost") == 0 and auto.get("SuctionMax") == 0:
            return values
    raise ReadbackError("Robot nie potwierdził włączenia osobnych ustawień pomieszczeń lub wyłączenia trybów automatycznych.")


def read(cloud, snapshot):
    from .rooms import decode_map, fetch_object
    model = getattr(cloud, "_model", None)
    if model not in COMMON_SETTINGS_MODELS:
        raise RuntimeError("Osobne ustawienia nie zostały udostępnione dla tego modelu.")
    response = cloud.send("action", {"did": str(cloud.device_id), "siid": 6, "aiid": 1,
        "in": [{"piid": 2, "value": '{"req_type":1,"frame_type":"I","force_type":1}'}]}, retry_count=0)
    if not isinstance(response, dict) or response.get("code") != 0 or not isinstance(response.get("out"), list):
        raise RuntimeError("Nie udało się odczytać ustawień pomieszczeń z bieżącej mapy.")
    props = {item.get("piid"): item.get("value") for item in response["out"] if isinstance(item, dict)}
    raw = props.get(1)
    if props.get(3):
        descriptor = props[3]
        if not isinstance(descriptor, str):
            raise RuntimeError("Nieznany format bieżącej mapy.")
        name, separator, key = descriptor.partition(",")
        raw = fetch_object(cloud, name).decode("utf-8") + (separator + key if separator else "")
    formats = json.loads((Path(__file__).parent / "map_formats.json").read_text(encoding="utf-8"))
    format_info = formats["models"].get(model.rsplit(".", 1)[-1])
    if not format_info:
        raise RuntimeError("Nieznany format mapy dla tego modelu.")
    identifier, metadata = decode_map(raw, format_info)
    # A live frame has its own map ID. Its embedded rism identifies the saved map.
    if "rism" in metadata:
        identifier, _ = decode_map(metadata["rism"], format_info)
    if (identifier != snapshot["map_id"]
            or ("curid" in metadata and str(metadata["curid"]) != str(snapshot["map_id"]))):
        raise RuntimeError("Bieżąca mapa różni się od wybranej mapy. Otwórz kreator ponownie.")
    try:
        data = metadata.get("cleanset")
        data = json.loads(data) if isinstance(data, str) else data
        if not isinstance(data, dict) or not data:
            raise ValueError()
        settings = {}
        for key, item in data.items():
            if (not str(key).isdecimal() or not 0 < int(key) < 64 or not isinstance(item, list)
                    or len(item) < 6 or any(type(value) is not int for value in item)
                    or item[0] not in (0, 1, 2, 3) or not 1 <= item[1] <= 32
                    or item[2] not in (1, 2, 3) or item[3] < 0 or item[4] not in (0, 1, 2)
                    or any(value < 0 for value in item[5:])):
                raise ValueError()
            settings[str(int(key))] = item.copy()
        if not {str(room["id"]) for room in snapshot["rooms"]}.issubset(settings):
            raise ValueError()
        return settings
    except (ValueError, TypeError):
        raise RuntimeError("Nie odczytano kompletnych ustawień pomieszczeń. Wybierz ustawienia wspólne.") from None


def validate(plan):
    entries = plan.get("individual")
    if (plan.get("profile") != "custom" or not isinstance(entries, list) or not entries
            or any(key in plan for key in ("suction", "max_suction", "cycles", "cleaning_route", "wetness"))
            or type(plan.get("map_id")) is not int):
        raise RuntimeError("Nieprawidłowe osobne ustawienia pomieszczeń.")
    ids = []
    for item in entries:
        if (not isinstance(item, dict) or type(item.get("id")) is not int or not 0 < item["id"] < 64
                or type(item.get("mode")) is not int or item["mode"] not in (0, 1, 2)
                or type(item.get("suction")) is not int or item["suction"] not in (0, 1, 2, 3)
                or type(item.get("cycles")) is not int or item["cycles"] not in (1, 2, 3)
                or not isinstance(item.get("original"), list) or len(item["original"]) < 6
                or any(type(value) is not int for value in item["original"])):
            raise RuntimeError("Nieprawidłowe parametry pomieszczenia.")
        if "cleaning_route" in item:
            from .cleaning import route_choices
            if (type(item["cleaning_route"]) is not int or item["cleaning_route"] not in route_choices(item["mode"])
                    or room_route(item["original"]) is None or item.get("route_supported") is False):
                raise RuntimeError("Nieprawidłowy rodzaj przejazdu pomieszczenia.")
        ids.append(item["id"])
        if "wetness" in item and (not valid_wetness(item["wetness"]) or item["mode"] == 0
                                  or room_level(item["original"]) is None):
            raise RuntimeError("Nieprawidłowe nawilżenie pomieszczenia.")
    target = plan.get("rooms") if plan.get("scope") == "rooms" else plan.get("all_rooms")
    if (not isinstance(target, list) or not target or any(type(value) is not int for value in target)
            or len(set(ids)) != len(ids) or len(set(target)) != len(target) or set(ids) != set(target)):
        raise RuntimeError("Ustawienia muszą obejmować dokładnie pomieszczenia wybrane do sprzątania.")


def same_settings(actual, expected):
    # Room order is controlled separately by cleanareaorder.
    return (set(actual) == set(expected) and all(
        actual[key][:3] + actual[key][4:] == item[:3] + item[4:] for key, item in expected.items()))


def start(cloud, plan, model):
    from . import cleaning, rooms
    validate(plan)
    if model not in COMMON_SETTINGS_MODELS:
        raise RuntimeError("Osobne ustawienia nie zostały udostępnione dla tego modelu.")
    values = cleaning.read_values(cloud)
    cleaning.ensure_idle(values)
    auto = cleaning.auto_settings(values["auto"])
    if not cleaning.suction_supported(model, values, auto) or auto.get("SmartHost") not in (0, 1, 2):
        raise RuntimeError("Nie odczytano ustawień robota. Sprzątanie nie zostało uruchomione.")
    if any("cleaning_route" in item for item in plan["individual"]) and not cleaning.route_supported(model, auto):
        raise RuntimeError("Robot nie udostępnił ustawień przejazdu. Sprzątanie nie zostało uruchomione.")
    if values["customized"] not in (0, 1):
        raise RuntimeError("Nie odczytano trybu ustawień pomieszczeń.")
    snapshot = rooms.read_rooms(cloud)
    available = {room["id"] for room in snapshot["rooms"]}
    target = plan["rooms"] if plan.get("scope") == "rooms" else plan["all_rooms"]
    if (snapshot["map_id"] != plan["map_id"] or not set(target).issubset(available)
            or (plan.get("scope") != "rooms" and set(target) != available)):
        raise RuntimeError("Mapa lub lista pomieszczeń zmieniła się. Otwórz kreator ponownie.")
    original = read(cloud, snapshot)
    expected = {key: value.copy() for key, value in original.items()}
    for item in plan["individual"]:
        key = str(item["id"])
        if item["original"] != original[key]:
            raise RuntimeError("Ustawienia pomieszczenia zmieniły się poza kreatorem. Otwórz go ponownie.")
        if item["mode"] != 1:
            expected[key][0] = item["suction"]
        expected[key][2] = item["cycles"]
        expected[key][4] = item["mode"]
        if "wetness" in item and item["wetness"] != room_level(original[key]):
            expected[key] = set_room_level(expected[key], item["wetness"])
        if "cleaning_route" in item:
            expected[key] = set_room_route(expected[key], item["cleaning_route"])
    rooms.segment_parameters(values)
    stage = "Wyłączenie CleanGenius i maksymalnego ssania"
    try:
        if auto["SmartHost"] != 0:
            cleaning.set_value(cloud, 4, 50, '{"k":"SmartHost","v":0}')
        if auto["SuctionMax"] != 0:
            cleaning.set_value(cloud, 4, 50, '{"k":"SuctionMax","v":0}')
        if not same_settings(original, expected):
            stage = "Zapis parametrów pomieszczeń"
            payload = {"customeClean": [[int(key)] + item[:3] + item[4:] for key, item in expected.items()]}
            response = cloud.send("action", {"did": str(cloud.device_id), "siid": 6, "aiid": 2,
                "in": [{"piid": 4, "value": json.dumps(payload, separators=(",", ":"))}]}, retry_count=0)
            if not isinstance(response, dict) or response.get("code") != 0:
                code = response.get("code") if isinstance(response, dict) else None
                raise ReadbackError("Brak potwierdzenia zapisu" + (f" (kod {code})" if type(code) is int else "") + ".")
            stage = "Odczyt parametrów po zapisie"
            verify_settings(cloud, snapshot, expected)
        stage = "Włączenie osobnych ustawień pomieszczeń"
        cleaning.set_value(cloud, 4, 26, 1)
        verify_enabled(cloud)
        stage = "Zapis i sprawdzenie kolejności pomieszczeń"
        if plan.get("scope") == "rooms":
            identifiers = target
            snapshot = rooms.apply_order(cloud, identifiers, snapshot)
        else:
            identifiers = [value for value in snapshot["sequence"] if value in available]
            identifiers += [room["id"] for room in snapshot["rooms"] if room["id"] not in identifiers]
        stage = "Sprawdzenie mapy przed startem"
        current_map = rooms.read_rooms(cloud)
        if current_map["map_id"] != plan["map_id"] or {room["id"] for room in current_map["rooms"]} != available:
            raise ReadbackError("Aktywna mapa lub lista pomieszczeń zmieniła się.")
        stage = "Końcowy odczyt parametrów pomieszczeń"
        final_settings = verify_settings(cloud, current_map, expected)
        stage = "Końcowe sprawdzenie trybu i gotowości robota"
        final = verify_enabled(cloud)
    except Exception as error:
        detail = str(error) if isinstance(error, ReadbackError) else "Nie udało się uzyskać potwierdzenia robota."
        raise RuntimeError("Etap: " + stage + ". " + detail + " Sprzątanie nie zostało uruchomione. "
                           "Część ustawień mogła już zostać zapisana. Otwórz kreator ponownie.") from None
    # With CUSTOMIZED_CLEANING=1 the verified cleanset overrides task water/fan fields,
    # as in upstream clean_segment(). Only explicitly selected wetness is edited.
    rooms.start_individual_rooms(cloud, identifiers, final, snapshot, final_settings)
    return {"message": "Robot potwierdził sprzątanie z osobnymi ustawieniami pomieszczeń."}

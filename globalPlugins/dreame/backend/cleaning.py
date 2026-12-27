"""Cleaning plans for supported Dreame models using shared MIoT mappings."""
import json
from .moisture import valid as valid_wetness, room_level
from .model_support import COMMON_SETTINGS_MODELS, IDLE_STATES
from .room_routes import room_route
from .errors import normalize_errors
from .model_features import L10S_ULTRA

PROPERTIES = {"state": (2, 1), "error": (2, 2), "task": (4, 7),
              "mode": (4, 23), "customized": (4, 26), "auto": (4, 50),
              "genius_mode": (28, 5), "suction": (4, 4), "wetness": (28, 1)}
MODE_NAMES = {0: "Odkurzanie", 1: "Mopowanie", 2: "Odkurzanie i mopowanie",
              3: "Najpierw odkurzanie, potem mopowanie"}
ROUTE_NAMES = {4: "Szybki", 1: "Standardowy", 2: "Intensywny", 3: "Głęboki"}
SUCTION_NAMES = {0: "Cichy", 1: "Standardowy", 2: "Silny", 3: "Turbo"}


def suction_supported(model, values, auto):
    return (model in COMMON_SETTINGS_MODELS and type(values.get("suction")) is int
            and values["suction"] in SUCTION_NAMES and type(auto.get("SuctionMax")) is int
            and auto["SuctionMax"] in (0, 1))


def suction_matches(plan, values):
    maximum = auto_settings(values["auto"]).get("SuctionMax")
    return ("suction" not in plan or (type(values["suction"]) is int and values["suction"] == plan["suction"]
            and type(maximum) is int and maximum == plan.get("max_suction", 0)))


def route_choices(mode):
    # Both enabled models expose the shared CLEANING_ROUTE enum.
    return [4, 1, 2, 3] if mode in (1, 3) else [4, 1]


def route_supported(model, auto):
    return (model in COMMON_SETTINGS_MODELS and type(auto.get("CleanRoute")) is int
            and auto["CleanRoute"] in ROUTE_NAMES)


def read_values(cloud, model=None):
    response = cloud.send("get_properties", [
        {"did": str(cloud.device_id), "siid": service, "piid": prop}
        for service, prop in PROPERTIES.values()], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError("Nie udało się odczytać ustawień sprzątania.")
    values = {(item.get("siid"), item.get("piid")): item.get("value")
              for item in response if isinstance(item, dict) and item.get("code") == 0}
    return normalize_errors({key: values.get(pair) for key, pair in PROPERTIES.items()},
                            model if model is not None else getattr(cloud, '_model', None))


def auto_settings(value):
    try:
        decoded = json.loads(value) if isinstance(value, str) else value
        if isinstance(decoded, dict) and "k" in decoded:
            decoded = [decoded]
        if isinstance(decoded, list):
            return {item["k"]: item["v"] for item in decoded
                    if isinstance(item, dict) and "k" in item and "v" in item}
    except (ValueError, TypeError):
        pass
    return {}


def ensure_idle(values):
    if values["error"] != 0:
        raise RuntimeError("Robot zgłasza błąd lub nie udało się sprawdzić błędów. Odczytaj stan robota.")
    if values["task"] != 0 or values["state"] not in IDLE_STATES:
        raise RuntimeError("Robot ma aktywne zadanie lub nie jest gotowy. "
                           "Zakończ zadanie przed rozpoczęciem nowego sprzątania w kreatorze.")
    if type(values["mode"]) is not int or values["mode"] < 0:
        raise RuntimeError("Nie udało się odczytać trybu sprzątania robota.")


def options(cloud, model=None):
    if model == L10S_ULTRA:
        from .legacy_cleaning import options as legacy_options
        return legacy_options(cloud)
    values = read_values(cloud, model)
    ensure_idle(values)
    auto = auto_settings(values["auto"])
    raw_mode = values["mode"] & 3
    mode = {0: 2, 2: 0, 1: 1, 3: 3}[raw_mode]
    result = {"genius_supported": "SmartHost" in auto and type(values["genius_mode"]) is int
            and values["genius_mode"] >= 0,
            "genius": auto.get("SmartHost", 0), "genius_mode": values["genius_mode"],
            "mode": mode, "rooms": [], "rooms_error": "",
            "route_supported": route_supported(model, auto),
            "cleaning_route": auto.get("CleanRoute") if type(auto.get("CleanRoute")) is int else None,
            "suction_supported": suction_supported(model, values, auto),
            "suction": values["suction"] if type(values["suction"]) is int else None,
            "max_suction": auto.get("SuctionMax") if type(auto.get("SuctionMax")) is int else None}
    result["wetness"] = values["wetness"] if model in COMMON_SETTINGS_MODELS and valid_wetness(values["wetness"]) else None
    result.update({"room_settings": {}, "room_settings_error": "Osobne ustawienia nie są dostępne dla tego modelu."})
    try:
        from .rooms import read_rooms
        snapshot = read_rooms(cloud)
        result.update({"rooms": snapshot["rooms"], "map_id": snapshot["map_id"], "sequence": snapshot["sequence"]})
    except RuntimeError as error:
        result["rooms_error"] = str(error)
    except Exception:
        result["rooms_error"] = "Nie udało się odczytać pomieszczeń. Możesz wybrać cały dom."
    if result["rooms"] and model in COMMON_SETTINGS_MODELS:
        try:
            from .room_settings import read
            result["room_settings"] = read(cloud, snapshot)
            result["room_settings_error"] = ""
        except RuntimeError as error:
            result["room_settings_error"] = str(error)
        except Exception:
            result["room_settings_error"] = "Nie udało się odczytać ustawień pomieszczeń. Wybierz ustawienia wspólne."
    return result


def validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("profile") not in ("custom", "genius"):
        raise RuntimeError("Nieprawidłowy plan sprzątania.")
    if type(plan.get("mode")) is not int or plan["mode"] not in MODE_NAMES:
        raise RuntimeError("Nieprawidłowy rodzaj sprzątania.")
    if 'water_level' in plan and (type(plan['water_level']) is not int or plan['water_level'] not in (1,2,3)
            or plan['profile'] != 'custom' or plan['mode'] not in (1,2)):
        raise RuntimeError('Niepoprawny poziom nawilżenia L10s Ultra.')
    if 'tight_mopping' in plan and (type(plan['tight_mopping']) is not int or plan['tight_mopping'] not in (0,1)
            or plan['profile'] != 'custom' or plan['mode'] not in (1,2)):
        raise RuntimeError('Niepoprawny rodzaj przejazdu L10s Ultra.')
    if "wetness" in plan and (not valid_wetness(plan["wetness"]) or plan["profile"] != "custom" or plan["mode"] == 0):
        raise RuntimeError("Nieprawidłowe nawilżenie dla wybranego rodzaju sprzątania.")
    if "cleaning_route" in plan and (plan["profile"] != "custom"
            or type(plan["cleaning_route"]) is not int or plan["cleaning_route"] not in route_choices(plan["mode"])):
        raise RuntimeError("Nieprawidłowy rodzaj przejazdu dla wybranego sprzątania.")
    if "suction" in plan and (plan["profile"] != "custom" or plan["mode"] == 1
            or type(plan["suction"]) is not int or plan["suction"] not in SUCTION_NAMES):
        raise RuntimeError("Nieprawidłowa siła ssania dla wybranego sprzątania.")
    if "max_suction" in plan and ("suction" not in plan or type(plan["max_suction"]) is not int
            or plan["max_suction"] not in (0, 1) or (plan["max_suction"] == 1 and plan["mode"] not in (0, 3))):
        raise RuntimeError("Maksymalne ssanie jest dostępne przy odkurzaniu lub odkurzaniu przed mopowaniem.")
    if plan["profile"] == "genius" and (
        plan["mode"] not in (2, 3) or type(plan.get("intensity")) is not int
        or plan["intensity"] not in (1, 2)
    ):
        raise RuntimeError("Nieprawidłowe ustawienia CleanGenius.")
    if plan.get("scope", "all") not in ("all", "rooms"):
        raise RuntimeError("Nieprawidłowy obszar sprzątania.")
    if "individual" in plan:
        from .room_settings import validate
        validate(plan)
    if "cycles" in plan:
        if plan["profile"] != "custom" or type(plan["cycles"]) is not int or plan["cycles"] not in (1, 2, 3):
            raise RuntimeError("Nieprawidłowa liczba cykli sprzątania.")
        if plan.get("scope", "all") == "all":
            identifiers = plan.get("all_rooms")
            if (type(plan.get("map_id")) is not int or not isinstance(identifiers, list) or not identifiers
                    or any(type(identifier) is not int or not 0 < identifier < 64 for identifier in identifiers)
                    or len(set(identifiers)) != len(identifiers)):
                raise RuntimeError("Liczba cykli dla całego domu wymaga listy pomieszczeń aktywnej mapy.")
    if plan.get("scope") == "rooms":
        identifiers = plan.get("rooms")
        if (not isinstance(identifiers, list) or not identifiers
                or any(type(identifier) is not int or not 0 < identifier < 64 for identifier in identifiers)
                or len(set(identifiers)) != len(identifiers) or type(plan.get("map_id")) is not int):
            raise RuntimeError("Zaznacz co najmniej jedno pomieszczenie na aktywnej mapie.")
    return plan


def describe(plan):
    validate_plan(plan)
    if "individual" in plan:
        lines = ["Własne ustawienia — osobne dla pomieszczeń."]
        for item in plan["individual"]:
            suction = "Ssanie nieużywane" if item["mode"] == 1 else "Ssanie: " + SUCTION_NAMES[item["suction"]]
            lines.append(f"{item.get('name', 'Pomieszczenie ' + str(item['id']))}: {MODE_NAMES[item['mode']]}, {suction}, cykle: {item['cycles']}.")
            route = item.get("cleaning_route", room_route(item["original"]))
            lines.append("Rodzaj przejazdu: " + ROUTE_NAMES.get(route, "zapisane ustawienie pomieszczenia") + ".")
            level = item.get("wetness", room_level(item["original"]))
            if item["mode"] != 0:
                lines.append(f"Nawilżenie mopów: poziom {level} z 32." if level is not None
                             else "Nawilżenie mopów: zapisane ustawienie pomieszczenia, nie odczytano poziomu.")
        return "\n".join(lines + ["Pozostałe parametry: zapisane ustawienia każdego pomieszczenia.",
            "Dodatkowe maksymalne ssanie będzie wyłączone. Kolejnością powtórzeń zajmie się robot.",
            "Ustawienia pomieszczeń i wybrana kolejność zostaną zapisane w robocie dopiero po Rozpocznij sprzątanie."])
    profile = ("CleanGenius — " + ("sprzątanie rutynowe" if plan["intensity"] == 1 else "sprzątanie dokładne")
               if plan["profile"] == "genius" else "Własne ustawienia")
    parameters = ("Robot dobierze parametry w trybie CleanGenius." if plan["profile"] == "genius"
                  else 'Nawilżenie mopów: ' + {1:'Niskie',2:'Średnie',3:'Wysokie'}[plan['water_level']] + '.' if 'water_level' in plan
                  else f"Nawilżenie mopów: poziom {plan['wetness']} z 32." if "wetness" in plan
                  else "Nawilżenie nieużywane przy samym odkurzaniu." if plan["mode"] == 0
                  else "Ilość wody: obecne ustawienie robota.")
    if plan["profile"] == "custom":
        if 'suction' in plan and 'max_suction' not in plan:
            parameters += '\nSiła ssania: ' + SUCTION_NAMES[plan['suction']] + '.'
        parameters += ("\nSiła ssania: " + SUCTION_NAMES[plan["suction"]] + ".\nMaksymalne ssanie: "
                       + ("Włączone" if plan.get("max_suction", 0) else "Wyłączone") + "."
                       if "suction" in plan and 'max_suction' in plan else "" if 'suction' in plan else "\nSsanie nie jest używane przy samym mopowaniu."
                       if plan["mode"] == 1 else "\nSiła ssania: obecne ustawienie robota.")
        parameters += ('\nRodzaj przejazdu: ' + ('Zagęszczony' if plan['tight_mopping'] else 'Standardowy') + '.'
                       if 'tight_mopping' in plan else "\nRodzaj przejazdu: " + ROUTE_NAMES[plan["cleaning_route"]] + "."
                       if "cleaning_route" in plan else "\nRodzaj przejazdu: obecne ustawienie robota.")
        if "cycles" in plan:
            parameters += f"\nLiczba cykli: {plan['cycles']} dla każdego pomieszczenia. Kolejnością powtórzeń zajmie się robot."
    area = "Obszar: cały dom na aktywnej mapie."
    if plan.get("scope", "all") == "all" and "cycles" in plan:
        area += "\nZadanie obejmie wszystkie pomieszczenia aktywnej mapy, z zachowaniem ich zapisanej kolejności."
    if plan.get("scope") == "rooms":
        names = plan.get("room_names", [])
        route = [f"{index}. {names[index - 1] if index <= len(names) else 'Pomieszczenie ' + str(identifier)}"
                 for index, identifier in enumerate(plan["rooms"], 1)]
        area = "Wybrane pomieszczenia, w kolejności:\n" + "\n".join(route) + "\nKolejność zostanie zapisana także w robocie."
    return (f"Tryb: {profile}.\nRodzaj: {MODE_NAMES[plan['mode']]}.\n"
            f"{area}\n{parameters}\n"
            "Ustawienia osobne dla pomieszczeń nie będą używane.\n"
            + ("Tryb i dokładność CleanGenius pozostaną zapisane w robocie."
               if plan['profile'] == 'genius' else
               "Rodzaj sprzątania, ustawienia przejazdu, ssania i nawilżenia pozostaną w robocie po zakończeniu zadania."))


def set_value(cloud, service, prop, value):
    response = cloud.send("set_properties", [{"did": str(cloud.device_id), "siid": service,
                                            "piid": prop, "value": value}], retry_count=0)
    confirmed = (isinstance(response, list) and len(response) == 1 and isinstance(response[0], dict)
                 and response[0].get("code") == 0 and response[0].get("siid") == service
                 and response[0].get("piid") == prop)
    if not confirmed:
        raise RuntimeError("Nie udało się potwierdzić zmiany ustawień. Sprzątanie nie zostało uruchomione. "
                           "Część ustawień mogła już zostać zmieniona; odczytaj je ponownie.")


def genius_matches(plan, values):
    return (values['customized'] in (None, 0)
            and auto_settings(values['auto']).get('SmartHost') == plan['intensity']
            and values['genius_mode'] == plan['mode'])


def start(cloud, plan, model=None):
    if model == L10S_ULTRA:
        from .legacy_cleaning import start as legacy_start
        return legacy_start(cloud, plan)
    if isinstance(plan,dict) and ('water_level' in plan or 'tight_mopping' in plan):
        raise RuntimeError('Parametry L10s nie pasują do wybranego modelu.')
    validate_plan(plan)
    if "individual" in plan:
        from .room_settings import start as start_individual
        return start_individual(cloud, plan, model)
    values = read_values(cloud, model)  # Recheck after the wizard; another app may have started a task.
    ensure_idle(values)
    auto = auto_settings(values["auto"])
    if "wetness" in plan and (model not in COMMON_SETTINGS_MODELS or not valid_wetness(values["wetness"])):
        raise RuntimeError("Nie odczytano nawilżenia mopów. Sprzątanie nie zostało uruchomione.")
    if "suction" in plan and not suction_supported(model, values, auto):
        raise RuntimeError("Nie odczytano ustawień ssania. Otwórz kreator ponownie. Sprzątanie nie zostało uruchomione.")
    if "cleaning_route" in plan and not route_supported(model, auto):
        raise RuntimeError("Nie odczytano obsługi rodzaju przejazdu. Otwórz kreator ponownie. Sprzątanie nie zostało uruchomione.")
    if plan["profile"] == "genius" and ("SmartHost" not in auto
            or type(values["genius_mode"]) is not int or values["genius_mode"] < 0):
        raise RuntimeError("Robot nie udostępnił ustawień CleanGenius. Sprzątanie nie zostało uruchomione.")
    if values["customized"] not in (None, 0, 1):
        raise RuntimeError("Nieznane ustawienia pomieszczeń. Sprzątanie nie zostało uruchomione.")
    snapshot = None
    selected_rooms = plan.get("scope") == "rooms"
    if selected_rooms or "cycles" in plan:
        from .rooms import read_rooms, segment_parameters
        snapshot = read_rooms(cloud)
        if snapshot["map_id"] != plan["map_id"]:
            raise RuntimeError("Aktywna mapa zmieniła się. Otwórz kreator ponownie.")
        available = {room["id"] for room in snapshot["rooms"]}
        if ((selected_rooms and not set(plan["rooms"]).issubset(available))
                or (not selected_rooms and set(plan["all_rooms"]) != available)):
            raise RuntimeError("Lista pomieszczeń zmieniła się. Otwórz kreator ponownie.")
        identifiers = (plan["rooms"] if selected_rooms else
                       [identifier for identifier in snapshot["sequence"] if identifier in available]
                       + [room["id"] for room in snapshot["rooms"] if room["id"] not in snapshot["sequence"]])
        segment_parameters(values)
    # Configure once and check every response before issuing START. No automatic retries.
    if "SmartHost" in auto and auto["SmartHost"] != 0:
        set_value(cloud, 4, 50, json.dumps({"k": "SmartHost", "v": 0}, separators=(",", ":")))
    if values["customized"] == 1:
        set_value(cloud, 4, 26, 0)
    if plan["profile"] == "genius":
        set_value(cloud, 28, 5, plan["mode"])
        set_value(cloud, 4, 50, json.dumps({"k": "SmartHost", "v": plan["intensity"]}, separators=(",", ":")))
    else:
        # Preserve the other fields in the packed mode property.
        wire_mode = {0: 2, 1: 1, 2: 0, 3: 3}[plan["mode"]]
        packed = (values["mode"] & ~3) | wire_mode
        set_value(cloud, 4, 23, packed)
        if "wetness" in plan:
            set_value(cloud, 28, 1, plan["wetness"])
        if "cleaning_route" in plan:
            set_value(cloud, 4, 50, json.dumps({"k": "CleanRoute", "v": plan["cleaning_route"]}, separators=(",", ":")))
        if "suction" in plan:
            # Match upstream: ordinary suction selection first disables SuctionMax.
            if auto["SuctionMax"] != 0:
                set_value(cloud, 4, 50, '{"k":"SuctionMax","v":0}')
            set_value(cloud, 4, 4, plan["suction"])
            if plan.get("max_suction", 0) == 1:
                set_value(cloud, 4, 50, '{"k":"SuctionMax","v":1}')
    confirmed = read_values(cloud, model)
    ensure_idle(confirmed)
    confirmed_auto = auto_settings(confirmed["auto"])
    matching = (confirmed["customized"] in (None, 0))
    if plan["profile"] == "genius":
        matching = genius_matches(plan, confirmed)
    else:
        matching = (matching and (confirmed["mode"] & 3) == wire_mode
                    and ("SmartHost" not in auto or confirmed_auto.get("SmartHost") == 0))
        if "cleaning_route" in plan:
            matching = matching and confirmed_auto.get("CleanRoute") == plan["cleaning_route"]
        matching = matching and suction_matches(plan, confirmed)
        if "wetness" in plan:
            matching = matching and type(confirmed["wetness"]) is int and confirmed["wetness"] == plan["wetness"]
    if not matching:
        raise RuntimeError("Robot nie potwierdził wybranego trybu. Sprzątanie nie zostało uruchomione. "
                           "Ustawienia mogły już zostać zmienione; otwórz kreator ponownie.")
    if snapshot:
        from .rooms import apply_order, start_rooms
        if selected_rooms:
            snapshot = apply_order(cloud, identifiers, snapshot)
        if plan['profile'] == 'genius':
            latest = read_rooms(cloud)
            if (latest['map_id'] != plan['map_id']
                    or not set(identifiers).issubset({room['id'] for room in latest['rooms']})):
                raise RuntimeError('Mapa lub lista pomieszczeń zmieniła się. Sprzątanie nie zostało uruchomione.')
        current = read_values(cloud, model)
        ensure_idle(current)
        if plan['profile'] == 'genius':
            if not genius_matches(plan, current):
                raise RuntimeError('Ustawienia CleanGenius zmieniły się. Sprzątanie nie zostało uruchomione.')
            start_rooms(cloud, identifiers, current, snapshot, cycles=1)
            return {'message': 'Robot potwierdził sprzątanie wybranych pomieszczeń w trybie CleanGenius. Robot dobierze parametry sprzątania.'}
        if (current["mode"] & 3) != wire_mode or auto_settings(current["auto"]).get("SmartHost", 0) != 0:
            raise RuntimeError("Tryb sprzątania zmienił się. Sprzątanie nie zostało uruchomione.")
        if "cleaning_route" in plan and auto_settings(current["auto"]).get("CleanRoute") != plan["cleaning_route"]:
            raise RuntimeError("Rodzaj przejazdu zmienił się. Sprzątanie nie zostało uruchomione.")
        if not suction_matches(plan, current):
            raise RuntimeError("Ustawienia ssania zmieniły się. Sprzątanie nie zostało uruchomione.")
        if "wetness" in plan and (type(current["wetness"]) is not int or current["wetness"] != plan["wetness"]):
            raise RuntimeError("Nawilżenie mopów zmieniło się. Sprzątanie nie zostało uruchomione.")
        start_rooms(cloud, identifiers, current, snapshot, cycles=plan.get("cycles", 1))
        area = "wybranych pomieszczeń" if selected_rooms else "wszystkich pomieszczeń aktywnej mapy"
        return {"message": f"Robot potwierdził sprzątanie {area}. Liczba cykli dla każdego pomieszczenia: {plan.get('cycles', 1)}."}
    from .client import send_action
    try:
        send_action(cloud, "2")
    except Exception:
        raise RuntimeError("Ustawienia zostały zapisane, ale brak potwierdzenia rozpoczęcia sprzątania. "
                           "Odczytaj stan przed ponownym uruchomieniem.") from None
    return {"message": "Robot potwierdził rozpoczęcie sprzątania. " + MODE_NAMES[plan["mode"]] + "."}

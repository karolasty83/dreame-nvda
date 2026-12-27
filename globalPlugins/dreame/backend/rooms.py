"""Read saved-map room metadata without rendering or retaining floor-plan images.

Based on map.py decode_map_partial/request_map_list in the pinned MIT-licensed
Tasshack project. Static model IVs are from its DEVICE_INFO, not account secrets.
"""
import base64
import hashlib
import json
from pathlib import Path
import time
import zlib

ROOM_TYPES = {1: "Salon", 2: "Główna sypialnia", 3: "Gabinet", 4: "Kuchnia", 5: "Jadalnia",
              6: "Łazienka", 7: "Balkon", 8: "Korytarz", 9: "Pomieszczenie gospodarcze",
              10: "Garderoba", 11: "Sala spotkań", 12: "Biuro", 13: "Siłownia",
              14: "Pokój rekreacyjny", 15: "Sypialnia"}


def decode_map(raw, format_info):
    if not isinstance(raw, str):
        raise RuntimeError("Nieznany format zapisanej mapy.")
    key = None
    if "," in raw:
        raw, key = raw.split(",", 1)
    try:
        data = base64.b64decode(raw.replace("_", "/").replace("-", "+"))
        if key:
            from Crypto.Cipher import AES
            iv = format_info.get("iv")
            if not iv:
                raise ValueError("Missing model format")
            data = AES.new(hashlib.sha256(key.encode()).hexdigest()[:32].encode(),
                           AES.MODE_CBC, iv.encode()).decrypt(data)
        data = zlib.decompress(data)
        if len(data) < 27:
            raise ValueError("Incomplete map header")
        map_id = int.from_bytes(data[:2], "little", signed=True)
        width = int.from_bytes(data[19:21], "little", signed=True)
        height = int.from_bytes(data[21:23], "little", signed=True)
        end = 27 + width * height
        if width < 0 or height < 0 or end > len(data):
            raise ValueError("Invalid map dimensions")
        metadata = json.loads(data[end:])
        if not isinstance(metadata, dict):
            raise ValueError("Invalid map metadata")
        return map_id, metadata
    except (ValueError, TypeError, KeyError, zlib.error):
        raise RuntimeError("Nie udało się odczytać metadanych pomieszczeń z mapy.") from None


def room_name(identifier, info):
    if info.get("name"):
        try:
            name = base64.b64decode(info["name"], validate=True).decode("utf-8").strip()
            if name:
                return name
        except (ValueError, TypeError):
            pass
    name = ROOM_TYPES.get(info.get("type"), f"Pomieszczenie {identifier}")
    index = info.get("index", 0)
    if type(index) is int and index > 0 and info.get("type") in ROOM_TYPES:
        name += f" {index + 1}"
    return name


def metadata_rooms(metadata):
    segments = metadata.get("seg_inf")
    if not isinstance(segments, dict):
        raise RuntimeError("Zapisana mapa nie udostępnia listy pomieszczeń.")
    hidden = {str(value) for value in metadata.get("delsr", [])}
    result = []
    for key, info in segments.items():
        if not str(key).isdecimal() or not isinstance(info, dict) or str(key) in hidden:
            continue
        identifier = int(key)
        if 0 < identifier < 64:
            result.append({"id": identifier, "name": room_name(identifier, info)})
    if not result:
        raise RuntimeError("Na aktywnej mapie nie znaleziono pomieszczeń.")
    return sorted(result, key=lambda room: room["id"])


def fetch_object(cloud, name):
    url = cloud.get_interim_file_url(name)
    if not url:
        raise RuntimeError("Nie udało się pobrać adresu danych mapy.")
    data = cloud.get_file(url, retry_count=0)
    if data is None:
        raise RuntimeError("Nie udało się pobrać danych mapy.")
    return data


def read_rooms(cloud, include_floor=False, include_identity=False, include_floor_properties=False):
    response = cloud.send("get_properties", [{"did": str(cloud.device_id), "siid": 6, "piid": 8}], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError("Nie udało się pobrać listy map.")
    value = next((entry.get("value") for entry in response if isinstance(entry, dict)
                  and entry.get("siid") == 6 and entry.get("piid") == 8 and entry.get("code") == 0), None)
    try:
        descriptor = json.loads(value) if isinstance(value, str) else value
        if not isinstance(descriptor, dict):
            raise ValueError()
        object_name = descriptor.get("object_name") or descriptor.get("obj_name")
        if not object_name:
            raise ValueError()
        maps = json.loads(fetch_object(cloud, object_name))
        selected = maps["curr_id"]
        entries = maps["mapstr"]
        if not isinstance(entries, list) or len(entries) > 30:
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise RuntimeError("Robot nie udostępnił zapisanej aktywnej mapy.") from None
    model = str(getattr(cloud, "_model", "")).rsplit(".", 1)[-1]
    formats = json.loads((Path(__file__).parent / "map_formats.json").read_text(encoding="utf-8"))["models"]
    format_info = formats.get(model, {})
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        raw = entry.get("map")
        if not raw and entry.get("rismobj"):
            raw = fetch_object(cloud, entry["rismobj"]).decode("utf-8")
        if not raw:
            continue
        map_id, metadata = decode_map(raw, format_info)
        if str(map_id) != str(selected):
            continue
        rooms = metadata_rooms(metadata)
        if include_identity:
            for room in rooms:
                room['room_id'] = metadata['seg_inf'][str(room['id'])].get('roomID')
        if include_floor_properties:
            for room in rooms:
                info = metadata['seg_inf'][str(room['id'])]
                room['floor'] = {key: info[key] for key in ('material', 'direction') if key in info}
        sequence = []
        if "cleanareaorder" in metadata:
            order = {}
            for item in metadata["cleanareaorder"]:
                if isinstance(item, dict):
                    order.update({int(key): value for key, value in item.items()
                                  if str(key).isdecimal() and type(value) is int and value > 0})
            sequence = sorted(order, key=order.get)
        elif isinstance(metadata.get("cleanset"), dict):
            order = {int(key): value[3] for key, value in metadata["cleanset"].items()
                     if str(key).isdecimal() and isinstance(value, list) and len(value) > 3
                     and type(value[3]) is int and value[3] > 0}
            sequence = sorted(order, key=order.get)
        result = {"map_id": map_id, "rooms": rooms, "sequence": sequence,
                "sequence_v2": ("cleanareaorder" in metadata or format_info.get("sequence_v2", False)
                                or format_info.get("map_v2", False)),
                "gen5": format_info.get("gen5", True)}
        if include_floor:
            result["floor_direction_available"] = any(
                isinstance(info, dict) and (info.get("material") in (3, 4) or
                    (info.get("material") == 1 and info.get("direction") in (0, 90)))
                for key, info in metadata.get("seg_inf", {}).items()
                if str(key) in {str(room["id"]) for room in rooms})
        if include_floor_properties:
            angle = metadata.get('mra', entry.get('angle', 0))
            try:
                rotation = int(angle) if type(angle) in (int, str) else None
            except ValueError:
                rotation = None
            result['rotation'] = rotation if rotation in (0, 90, 180, 270) else None
        return result
    raise RuntimeError("Nie znaleziono aktywnej mapy. Otwórz mapę w aplikacji Dreame i spróbuj ponownie.")


def apply_order(cloud, room_ids, snapshot):
    available = [room["id"] for room in snapshot["rooms"]]
    if any(identifier not in available for identifier in room_ids):
        raise RuntimeError("Lista pomieszczeń zmieniła się. Otwórz kreator ponownie.")
    remaining = [identifier for identifier in snapshot["sequence"] if identifier in available and identifier not in room_ids]
    remaining += [identifier for identifier in available if identifier not in room_ids and identifier not in remaining]
    complete = room_ids + remaining
    payload = ({"cleanareaorder": [{str(identifier): index} for index, identifier in enumerate(complete, 1)]}
               if snapshot["sequence_v2"] else {"cleanOrder": complete})
    response = cloud.send("action", {"did": str(cloud.device_id), "siid": 6, "aiid": 2,
                          "in": [{"piid": 4, "value": json.dumps(payload, separators=(",", ":"))}]}, retry_count=0)
    if not isinstance(response, dict) or response.get("code") != 0:
        raise RuntimeError("Nie udało się zapisać kolejności pomieszczeń. Sprzątanie nie zostało uruchomione.")
    # A map edit may take a short time to appear in the saved-map file.
    for delay in (0, 1, 2, 3, 4, 5):
        if delay:
            time.sleep(delay)
        updated = read_rooms(cloud)
        if updated["map_id"] != snapshot["map_id"]:
            raise RuntimeError("Aktywna mapa zmieniła się. Sprzątanie nie zostało uruchomione.")
        if updated["sequence"][:len(room_ids)] == room_ids:
            return updated
    raise RuntimeError("Robot nie potwierdził kolejności pomieszczeń. Nie uruchomiono sprzątania; "
                       "kolejność mogła już zostać zmieniona.")


def segment_parameters(values):
    fan = values.get("suction")
    water = (values["mode"] >> 16) & 255
    wetness = values.get("wetness")
    if type(wetness) is int and 1 <= wetness <= 32:
        water = 1 if wetness < 6 else 3 if wetness > 26 else 2
    if type(fan) is not int or fan not in (0, 1, 2, 3) or water not in (1, 2, 3):
        raise RuntimeError("Nie odczytano parametrów ssania lub wody. Sprzątanie nie zostało uruchomione.")
    return fan, water


def start_rooms(cloud, room_ids, values, snapshot, cycles=1):
    if type(cycles) is not int or cycles not in (1, 2, 3):
        raise RuntimeError("Nieprawidłowa liczba cykli sprzątania.")
    fan, water = segment_parameters(values)
    cleanlist = [[identifier, cycles, fan, water, 1 if snapshot["gen5"] else index]
                 for index, identifier in enumerate(room_ids, 1)]
    send_segments(cloud, cleanlist)


def start_individual_rooms(cloud, room_ids, values, snapshot, settings):
    _, water = segment_parameters(values)
    cleanlist = [[identifier, settings[str(identifier)][2], settings[str(identifier)][0], water,
                  1 if snapshot["gen5"] else index] for index, identifier in enumerate(room_ids, 1)]
    send_segments(cloud, cleanlist)


def send_segments(cloud, cleanlist):
    response = cloud.send("action", {"did": str(cloud.device_id), "siid": 4, "aiid": 1,
                          "in": [{"piid": 1, "value": 18},
                                 {"piid": 10, "value": json.dumps({"selects": cleanlist}, separators=(",", ":"))}]},
                          retry_count=0)
    if not isinstance(response, dict) or response.get("code") != 0:
        code = response.get('code') if isinstance(response, dict) else None
        detail = f' (kod: {code})' if type(code) is int else ''
        raise RuntimeError("Brak potwierdzenia startu pomieszczeń" + detail + ". Odczytaj stan przed ponownym uruchomieniem.")

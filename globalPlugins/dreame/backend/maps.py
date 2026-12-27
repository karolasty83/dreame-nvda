"""Active-map room names. Rename one room and verify the saved map."""
import base64
import json
import time
from .rooms import read_rooms
from .room_floor import floor_properties, MATERIALS, READ_ONLY_MATERIALS, DIRECTIONS
from .model_features import L10S_ULTRA
from .station_settings import SUPPORTED_MODELS


def read(cloud):
    snapshot = read_rooms(cloud, include_identity=True, include_floor_properties=True)
    model = getattr(cloud, '_model', None)
    direction_supported = model in SUPPORTED_MODELS and model != L10S_ULTRA
    for room in snapshot['rooms']:
        material, direction = floor_properties(room['floor'], snapshot['rotation'], direction_supported)
        label = MATERIALS.get(material, READ_ONLY_MATERIALS.get(material, 'Brak odczytu'))
        description = 'rodzaj podłogi: ' + label.lower()
        if material == 1 and direction_supported:
            description += ', kierunek względem mapy: ' + DIRECTIONS.get(direction, 'Brak odczytu').lower()
        room['floor_description'] = description
    return snapshot


def rename(cloud, identifier, name, original):
    if type(identifier) is not int or not isinstance(name, str) or not name.strip():
        raise RuntimeError('Wpisz nazwę pomieszczenia.')
    name = name.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise RuntimeError('Nazwa pomieszczenia nie może zawierać znaków sterujących.')
    if not isinstance(original, dict) or not isinstance(original.get('rooms'), list):
        raise RuntimeError('Odśwież listę pomieszczeń przed zmianą nazwy.')
    previous = next((room for room in original['rooms'] if room.get('id') == identifier), None)
    current = read(cloud)
    room = next((room for room in current['rooms'] if room['id'] == identifier), None)
    if (current['map_id'] != original.get('map_id') or not previous or not room
            or any(room.get(key) != previous.get(key) for key in ('id', 'name', 'room_id'))):
        raise RuntimeError('Mapa lub nazwa pomieszczenia zmieniła się. Odśwież listę i spróbuj ponownie.')
    if name == room['name']:
        return {'maps': current, 'message': 'Nazwa pomieszczenia nie została zmieniona.'}
    info = {'name': base64.b64encode(name.encode('utf-8')).decode('ascii'), 'type': 0, 'index': 0}
    if room.get('room_id'):
        info['roomID'] = room['room_id']
    payload = {'nsr': {str(identifier): info}, 'mapid': current['map_id']}
    response = cloud.send('action', {'did': str(cloud.device_id), 'siid': 6, 'aiid': 2,
        'in': [{'piid': 4, 'value': json.dumps(payload, separators=(',', ':'))}]}, retry_count=0)
    if not isinstance(response, dict) or response.get('code') != 0:
        raise RuntimeError('Brak potwierdzenia zmiany nazwy. Odśwież listę przed ponowną próbą.')
    for delay in (0, 1, 2, 3, 4):
        if delay:
            time.sleep(delay)
        try:
            updated = read(cloud)
        except Exception:
            continue
        if updated['map_id'] != current['map_id']:
            raise RuntimeError('Aktywna mapa zmieniła się. Odśwież listę; nazwa mogła już zostać zapisana.')
        changed = next((item for item in updated['rooms'] if item['id'] == identifier), None)
        if changed and changed['name'] == name and changed.get('room_id') == room.get('room_id'):
            return {'maps': updated, 'message': 'Zmieniono nazwę pomieszczenia na ' + name + '.'}
    raise RuntimeError('Nie potwierdzono nowej nazwy odczytem. Nazwa mogła już zostać zapisana. Odśwież listę.')

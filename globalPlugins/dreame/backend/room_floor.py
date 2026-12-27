"""Single-room floor metadata and nsm writes, following Tasshack's map editor."""
import json
import time

from .rooms import read_rooms
from .model_features import L10S_ULTRA
from .station_settings import SUPPORTED_MODELS, _firmware


MATERIALS = {0: 'Nie określono', 1: 'Drewno / panele', 2: 'Płytki'}
READ_ONLY_MATERIALS = {5: 'Dywan o średnim włosiu', 6: 'Dywan o krótkim włosiu', 7: 'Dywan'}
DIRECTIONS = {0: 'Poziomo', 90: 'Pionowo'}


def floor_properties(raw, rotation, direction_supported):
    material = raw.get('material', 0)
    direction = raw.get('direction')
    if type(material) is not int:
        material = None
    if material in (3, 4):
        direction = 90 if material == 3 else 0
        material = 1
    if material == 1 and direction_supported:
        # Upstream defaults unassigned wood direction to 0 in map coordinates.
        direction = 0 if direction is None else direction
        if type(direction) is not int or direction not in DIRECTIONS or rotation is None:
            direction = None
        elif rotation in (90, 270):
            direction = 90 if direction == 0 else 0
    else:
        direction = None
    return material, direction


def read(cloud, identifier, map_id):
    if type(identifier) is not int or type(map_id) is not int:
        raise RuntimeError('Odśwież listę pomieszczeń i wybierz pomieszczenie.')
    snapshot = read_rooms(cloud, include_identity=True, include_floor_properties=True)
    if snapshot['map_id'] != map_id:
        raise RuntimeError('Aktywna mapa zmieniła się. Odśwież listę pomieszczeń.')
    room = next((item for item in snapshot['rooms'] if item['id'] == identifier), None)
    if room is None:
        raise RuntimeError('Nie znaleziono pomieszczenia na aktywnej mapie. Odśwież listę.')
    model = getattr(cloud, '_model', None)
    editable = model in SUPPORTED_MODELS
    direction_supported = editable and model != L10S_ULTRA
    if model == L10S_ULTRA:
        firmware = _firmware(cloud)
        editable = firmware is not None and firmware >= 1131
    raw = room['floor']
    rotation = snapshot['rotation']
    material, direction = floor_properties(raw, rotation, direction_supported)
    note = ('Poziomo i pionowo określają kierunek desek lub paneli względem obróconej mapy. '
            'Kierunek jest dostępny dla drewna i paneli. '
            'W ustawieniach podłogi można osobno włączyć sprzątanie wzdłuż jej kierunku.')
    if not editable:
        note += ' Edycja podłogi jest niedostępna dla tego modelu lub wersji oprogramowania robota.'
    if rotation is None:
        note += ' Nie odczytano obrotu mapy, więc wybór kierunku jest niedostępny.'
    if not direction_supported:
        note += ' Ten model nie udostępnia wyboru kierunku podłogi.'
    return dict(map_id=map_id, id=identifier, name=room['name'], room_id=room.get('room_id'),
                material=material, direction=direction, raw_floor=raw, rotation=rotation,
                editable=editable, direction_supported=direction_supported and rotation is not None,
                note=note)


def apply(cloud, identifier, material, direction, original):
    if (not isinstance(original, dict) or type(material) is not int or material not in MATERIALS
            or (direction is not None and (type(direction) is not int or direction not in DIRECTIONS))):
        raise RuntimeError('Nieprawidłowe właściwości podłogi.')
    current = read(cloud, identifier, original.get('map_id'))
    if not current['editable']:
        raise RuntimeError('Edycja podłogi jest niedostępna dla tego robota.')
    for key in ('map_id', 'id', 'room_id', 'rotation', 'raw_floor'):
        if key not in original or original[key] != current[key]:
            raise RuntimeError('Mapa lub właściwości pomieszczenia zmieniły się. Odczytaj je ponownie przed zapisem.')
    if material != 1:
        direction = None
    if direction is not None and not current['direction_supported']:
        raise RuntimeError('Nie można ustawić kierunku podłogi dla tego modelu lub obrotu mapy.')
    if material == 1 and current['direction_supported'] and direction is None:
        raise RuntimeError('Wybierz poziomy lub pionowy kierunek desek.')
    if material == current['material'] and direction == current['direction']:
        return {'room_floor': current, 'message': 'Właściwości podłogi są już zapisane.'}
    info = {'material': material}
    if direction is not None:
        info['direction'] = 90 - direction if current['rotation'] in (90, 270) else direction
    payload = {'nsm': {str(identifier): info}, 'mapid': current['map_id']}
    try:
        response = cloud.send('action', {'did': str(cloud.device_id), 'siid': 6, 'aiid': 2,
            'in': [{'piid': 4, 'value': json.dumps(payload, separators=(',', ':'))}]}, retry_count=0)
    except Exception:
        response = None
    if not isinstance(response, dict) or response.get('code') != 0:
        raise RuntimeError('Brak potwierdzenia zapisu podłogi. Odczytaj ponownie przed kolejną próbą.')
    for delay in (0, 1, 2, 3, 4):
        if delay:
            time.sleep(delay)
        try:
            updated = read(cloud, identifier, current['map_id'])
        except Exception:
            continue
        if updated['room_id'] != current['room_id'] or updated['rotation'] != current['rotation']:
            raise RuntimeError('Mapa zmieniła się podczas zapisu. Odczytaj ponownie właściwości podłogi.')
        if updated['material'] == material and updated['direction'] == direction:
            return {'room_floor': updated, 'message': 'Zapisano i sprawdzono właściwości podłogi.'}
    raise RuntimeError('Nie potwierdzono właściwości podłogi odczytem. Zmiany mogły zostać zapisane. Odczytaj ponownie.')

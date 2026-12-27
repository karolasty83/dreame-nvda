"""Read cleaning events and their historical room metadata; never start a task."""
import json
from datetime import datetime
from pathlib import Path

from .rooms import decode_map, fetch_object, metadata_rooms

RESULTS = {0: 'Przerwane', 1: 'Zakończone', 2: 'Zakończone ręcznie', 3: 'Błąd'}


def parse_event(event):
    data = event.get('history', event.get('value'))
    if isinstance(data, str):
        data = json.loads(data)
    if not isinstance(data, list):
        raise ValueError('Invalid event')
    fields = {item['piid']: item.get('value', item.get('val')) for item in data
              if isinstance(item, dict) and 'piid' in item}
    stamp = fields.get(8)
    if type(stamp) not in (int, float) or stamp <= 0:
        raise ValueError('Missing start time')
    date = datetime.fromtimestamp(stamp).strftime('%d.%m.%Y, %H:%M')
    props = fields.get(10, {})
    if isinstance(props, str):
        props = json.loads(props)
    if not isinstance(props, dict):
        props = {}
    # Values 1 and 2 verified on X40 historical events. Do not guess other codes
    # or infer mopping from mounted pads or today's active cleaning settings.
    mode = {1: 'Mopowanie', 2: 'Odkurzanie'}.get(props.get('mooClean'), 'Rodzaj sprzątania nieustalony')
    if props.get('customeClean') == 1:
        mode = 'Własne ustawienia pomieszczeń'
    if props.get('cmc') == 2:
        mode = 'CleanGenius, ' + mode.lower()
    area = fields.get(3)
    duration = fields.get(2)
    return dict(timestamp=stamp, date=date, kind=mode,
                area=area if type(area) in (int, float) and area >= 0 else None,
                duration=duration if type(duration) in (int, float) and duration >= 0 else None,
                result=RESULTS.get(fields.get(13), 'Wynik nieustalony')), fields.get(9)


def historical_rooms(cloud, descriptor, format_info):
    if not isinstance(descriptor, str) or not descriptor:
        raise RuntimeError('Brak mapy historycznej')
    name, separator, key = descriptor.partition(',')
    raw = fetch_object(cloud, name).decode('utf-8')
    if separator and ',' not in raw:
        raw += ',' + key
    _, metadata = decode_map(raw, format_info)
    saved = metadata
    if isinstance(metadata.get('rism'), str):
        _, saved = decode_map(metadata['rism'], format_info)
    names = {room['id']: room['name'] for room in metadata_rooms(saved)}
    selected = metadata.get('sa')
    if not isinstance(selected, list) or not selected:
        # An absent selection is not proof that all rooms were cleaned.
        raise RuntimeError('Brak listy wybranych pomieszczeń')
    identifiers = []
    for item in selected:
        if not isinstance(item, list) or not item or type(item[0]) is not int or item[0] <= 0:
            raise RuntimeError('Nieznana lista pomieszczeń')
        if item[0] not in identifiers:
            identifiers.append(item[0])
    order = {}
    for item in saved.get('cleanareaorder', []):
        if isinstance(item, dict):
            order.update({int(k): v for k, v in item.items()
                          if str(k).isdecimal() and type(v) is int and v > 0})
    if not order:
        cleanset = metadata.get('cleanset', {})
        if isinstance(cleanset, str):
            cleanset = json.loads(cleanset)
        if isinstance(cleanset, dict):
            order = {int(k): v[3] for k, v in cleanset.items() if str(k).isdecimal()
                     and isinstance(v, list) and len(v) > 3 and type(v[3]) is int and v[3] > 0}
    ordered = all(identifier in order for identifier in identifiers)
    if ordered:
        identifiers.sort(key=order.get)
    return [names.get(identifier, f'Pomieszczenie {identifier}') for identifier in identifiers], ordered


def quantity(value, singular, few, many):
    if value == 1:
        unit = singular
    elif value == int(value) and 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        unit = few
    else:
        unit = many
    return f'{value:g} {unit}'


def describe(record):
    area = (quantity(record['area'], 'metr kwadratowy', 'metry kwadratowe', 'metrów kwadratowych')
            if record['area'] is not None else 'Powierzchnia nieustalona')
    rooms = record.get('rooms')
    if rooms:
        room_text = f"Liczba wybranych pomieszczeń: {len(rooms)}. "
        room_text += ('Zapisana kolejność: ' if record['ordered'] else 'Pomieszczenia: ') + ', '.join(rooms)
    else:
        room_text = 'Pomieszczenia: brak danych'
    record['label'] = f"{record['date']}, {record['kind']}, {area}. {room_text}"
    duration = (quantity(record['duration'], 'minuta', 'minuty', 'minut')
                if record['duration'] is not None else 'Brak danych')
    record['details'] = f"{record['result']}. Czas trwania: {duration}.\n{room_text}."
    return record


def read(cloud):
    events = cloud.get_device_event('4.1', limit=50)
    if not isinstance(events, list):
        raise RuntimeError('Nie udało się odczytać historii sprzątania. Spróbuj ponownie.')
    formats = json.loads((Path(__file__).parent / 'map_formats.json').read_text(encoding='utf-8'))['models']
    model = str(getattr(cloud, '_model', '')).rsplit('.', 1)[-1]
    parsed = []
    skipped = 0
    for event in events:
        try:
            parsed.append(parse_event(event))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
            skipped += 1
    parsed.sort(key=lambda pair: pair[0]['timestamp'], reverse=True)
    records, seen = [], set()
    for record, descriptor in parsed:
        if record['timestamp'] in seen:
            continue
        seen.add(record['timestamp'])
        try:
            record['rooms'], record['ordered'] = historical_rooms(cloud, descriptor, formats.get(model, {}))
        except Exception:
            # An expired map must not hide an otherwise readable historical task.
            # Never include descriptors, URLs or decryption keys in the response.
            record.update(rooms=None, ordered=False)
        records.append(describe(record))
        if len(records) == 30:
            break
    if events and not records:
        raise RuntimeError('Robot zwrócił historię w nieobsługiwanym formacie.')
    return {'records': records, 'skipped': skipped}

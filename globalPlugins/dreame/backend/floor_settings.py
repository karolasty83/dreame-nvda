"""Floor preferences using shared MIoT keys; no cleaning or mop actions."""
import json
import time
from .rooms import read_rooms
from .model_features import SETTINGS_MODELS, L10S_ULTRA, filter_values
from .model_support import IDLE_STATES
from .errors import normalize_errors

FIELDS = {'switches': (4, 50), 'auto_mount': (4, 45), 'ai': (4, 22),
          'task': (4, 7), 'error': (2, 2), 'state': (2, 1)}
SWITCHES = {'collision': 'LessColl', 'recleaning': 'SmartAutoMop', 'direction': 'MaterialDirectionClean'}
LABELS = {'collision': 'Tryb unikania zderzeń', 'recleaning': 'Automatyczne ponowne czyszczenie',
          'auto_mount': 'Automatyczne zdejmowanie i montowanie nakładek mopujących',
          'direction': 'Czyszczenie wzdłuż kierunku podłogi',
          'stains': 'Rozpoznawanie plam (funkcja laboratoryjna)'}
RECLEANING = [(0, 'Wyłączone'), (1, 'Tylko w dokładnym CleanGenius'), (2, 'W obu trybach CleanGenius')]


def unavailable(note):
    return dict(values={}, editable=False, enabled={}, note=note)


def properties(cloud, fields, model=None):
    response = cloud.send('get_properties', [dict(did=str(cloud.device_id), siid=s, piid=p)
                                           for s, p in fields.values()], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError('Nie udało się odczytać ustawień podłogi.')
    pairs = {(x.get('siid'), x.get('piid')): x.get('value') for x in response
             if isinstance(x, dict) and x.get('code') == 0}
    return normalize_errors({key: pairs.get(pair) for key, pair in fields.items()},
                            model if model is not None else getattr(cloud, '_model', None))


def read(cloud, model):
    if model not in SETTINGS_MODELS:
        return unavailable('Ustawienia podłogi nie zostały udostępnione dla tego modelu.')
    raw = properties(cloud, FIELDS, model=model)
    try:
        items = json.loads(raw['switches']) if isinstance(raw['switches'], str) else raw['switches']
        switches = {x['k']: x.get('v') for x in items if isinstance(x, dict) and 'k' in x} if isinstance(items, list) else {}
    except (ValueError, TypeError):
        switches = {}
    values = {}
    for key, name in SWITCHES.items():
        value = switches.get(name)
        allowed = (-2, -1, 0, 1, 2) if key == 'recleaning' else (0, 1)
        if type(value) is int and value in allowed:
            values[key] = max(0, value)
    if type(raw['auto_mount']) is int and raw['auto_mount'] in (0, 1):
        values['auto_mount'] = raw['auto_mount']
    ai = raw['ai']
    if type(ai) is int and 0 <= ai <= 0x7fffffff:
        values['stains'] = int(bool(ai & 8))
    values = filter_values(model, 'floor', values)
    ready = (type(raw['task']) is int and raw['task'] == 0 and type(raw['error']) is int
             and raw['error'] == 0 and type(raw['state']) is int and raw['state'] in IDLE_STATES)
    saved_map = False
    direction = False
    try:
        if model == L10S_ULTRA:
            raise RuntimeError('L10s does not expose direction cleaning')
        snapshot = read_rooms(cloud, include_floor=True)
        saved_map = bool(snapshot.get('rooms'))
        direction = snapshot.get('floor_direction_available') is True
    except Exception:
        pass
    enabled = {key: ready and key in values for key in LABELS}
    enabled['recleaning'] &= saved_map
    enabled['direction'] &= direction
    enabled['stains'] &= type(ai) is int and bool(ai & 2)
    notes = [
        'Zastosuj i OK zapisują zmiany w robocie. Odczytaj ponownie porzuca niezapisane zmiany.',
        'Ponowne czyszczenie dotyczy dodatkowego mopowania zabrudzonych obszarów w CleanGenius, a nie liczby cykli całego domu.',
        'Wyłączenie automatycznej obsługi mopów wyłącza możliwość zdejmowania mopów przed dywanami. Stan kategorii dywanów zostanie odświeżony po zapisie.',
        'Kierunek podłogi korzysta z oznaczeń drewna i jego ułożenia na zapisanej mapie.',
        'Rozpoznawanie plam wymaga nadrzędnego wykrywania przeszkód AI. Jest odrębne od omijania plam.'
    ]
    if not ready:
        notes.append('Edycja niedostępna: robot ma zadanie, błąd lub nie odczytano gotowości.')
    if not saved_map:
        notes.append('Nie potwierdzono zapisanej mapy: ponowne czyszczenie i kierunek podłogi są niedostępne.')
    elif not direction:
        notes.append('Na zapisanej mapie nie potwierdzono drewna z ustawionym kierunkiem ułożenia.')
    if type(ai) is int and not ai & 2:
        notes.append('Rozpoznawanie plam jest niedostępne, ponieważ wykrywanie przeszkód AI jest wyłączone.')
    missing = [label for key, label in LABELS.items() if key not in values]
    if missing:
        notes.append('Brak poprawnego odczytu: ' + ', '.join(missing) + '.')
    if model == L10S_ULTRA:
        notes = ['Zastosuj i OK zapisują tryb unikania zderzeń. Odczytaj ponownie porzuca niezapisane zmiany.',
                 'L10s Ultra nie obsługuje dostępnych w X40 opcji CleanGenius, automatycznego zdejmowania mopów, '
                 'czyszczenia wzdłuż kierunku podłogi ani rozpoznawania plam.',
                 'Edycja wymaga braku zadania i błędów robota.']
    return dict(values=values, editable=ready, enabled=enabled, note='\n'.join(notes),
                _raw=raw, _switches=switches)


def prepare(cloud, model, changes, original):
    if not isinstance(changes, dict) or not isinstance(original, dict):
        raise RuntimeError('Niepoprawne ustawienia podłogi.')
    for key, value in changes.items():
        if key not in LABELS or type(value) is not int or value not in ((0, 1, 2) if key == 'recleaning' else (0, 1)):
            raise RuntimeError('Niepoprawna wartość ustawienia podłogi.')
    current = read(cloud, model)
    for key, value in changes.items():
        if not current['enabled'].get(key) or key not in original:
            raise RuntimeError('Ustawienie podłogi niedostępne: ' + LABELS[key] + '. Odczytaj ponownie.')
        if current['values'][key] not in (original[key], value):
            raise RuntimeError('Ustawienia podłogi zmieniły się poza oknem. Odczytaj ponownie.')
    return current


def apply(cloud, model, changes, original):
    current = prepare(cloud, model, changes, original)
    try:
        for key, value in changes.items():
            if current['values'][key] == value:
                continue
            pair = FIELDS['switches'] if key in SWITCHES else FIELDS['auto_mount' if key == 'auto_mount' else 'ai']
            if key in SWITCHES:
                previous = current['_switches'][SWITCHES[key]]
                stored = -previous if key == 'recleaning' and value == 0 and previous > 0 else value
                payload = json.dumps({'k': SWITCHES[key], 'v': stored}, separators=(',', ':'))
            elif key == 'stains':
                # Re-read the shared mask immediately before writing; retain unrelated AI bits.
                ai = properties(cloud, {'ai': FIELDS['ai']})['ai']
                if type(ai) is not int or not 0 <= ai <= 0x7fffffff or not ai & 2:
                    raise RuntimeError()
                if int(bool(ai & 8)) not in (original[key], value):
                    raise RuntimeError()
                payload = ai | 8 if value else ai & ~8
            else:
                payload = value
            service, prop = pair
            result = cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=service,
                                piid=prop, value=payload)], retry_count=0)
            if (not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict)
                    or result[0].get('code') != 0 or result[0].get('siid') != service or result[0].get('piid') != prop):
                raise RuntimeError()
        confirmed = current
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            confirmed = read(cloud, model)
            if all(confirmed['values'].get(key) == value for key, value in changes.items()):
                break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError('Nie potwierdzono całego zapisu ustawień podłogi. Część ustawień mogła zostać zmieniona. '
                           'Użyj Odczytaj ponownie.') from None
    return {'floor_settings': confirmed, 'message': 'Zapisano i sprawdzono ustawienia podłogi.'}

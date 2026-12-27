"""Remaining accessory lifetime and explicit, single-counter reset actions."""
import time
import math
from .floor_settings import properties
from .model_features import SETTINGS_MODELS
from .model_support import IDLE_STATES

ITEMS = {'filter': ('Filtr', 11, 1), 'side': ('Szczotka boczna', 10, 2),
         'main': ('Szczotka główna', 9, 2), 'sensors': ('Czujniki', 16, 1)}
FIELDS = {key: (service, prop) for key, (label, service, prop) in ITEMS.items()}
HOURS = {'filter': (11, 2), 'side': (10, 1), 'main': (9, 1), 'sensors': (16, 2)}
FIELDS.update({key + '_hours': pair for key, pair in HOURS.items()})
FIELDS.update(task=(4, 7), state=(2, 1), error=(2, 2))
NOTE = ('Procent oznacza pozostałą szacowaną żywotność, a nie wykorzystane zużycie. '
        'Godziny są odczytywane osobno z robota i oznaczają pozostały czas pracy, nie czas zegarowy. '
        'Dla czujników jest to interwał do czyszczenia. Wartości mogą być zaokrąglone niezależnie. '
        'Reset wykonuj po odpowiedniej konserwacji lub wymianie akcesorium. '
        'Reset zmienia licznik w robocie; nie czyści fizycznie akcesorium. '
        'Działa od razu po osobnym potwierdzeniu i nie wymaga Zastosuj ani OK.')


def unavailable(note):
    return {'items': [], 'reset_available': False, 'note': note}


def read(cloud, model):
    if model not in SETTINGS_MODELS:
        return unavailable('Użycie akcesoriów nie zostało udostępnione dla tego modelu.')
    raw = properties(cloud, FIELDS, model=model)
    items = [{'id': key, 'label': label, 'remaining': raw[key],
              'hours': raw[key + '_hours'] if type(raw[key + '_hours']) in (int, float)
              and math.isfinite(raw[key + '_hours']) and raw[key + '_hours'] >= 0 else None}
             for key, (label, service, prop) in ITEMS.items()
             if type(raw[key]) is int and 0 <= raw[key] <= 100]
    ready = (type(raw['task']) is int and raw['task'] == 0 and type(raw['error']) is int
             and raw['error'] == 0 and type(raw['state']) is int and raw['state'] in IDLE_STATES)
    missing = [label for key, (label, service, prop) in ITEMS.items() if key not in {x['id'] for x in items}]
    note = NOTE
    if missing:
        note += '\nBrak poprawnego odczytu: ' + ', '.join(missing) + '.'
    missing_hours = [x['label'] for x in items if x['hours'] is None]
    if missing_hours:
        note += '\nBrak odczytu pozostałych godzin: ' + ', '.join(missing_hours) + '.'
    if not ready:
        note += '\nReset niedostępny: robot ma zadanie, błąd lub nie odczytano jego gotowości.'
    return {'items': items, 'reset_available': ready, 'note': note}


def reset(cloud, model, item, confirmed, original):
    if (not isinstance(item, str) or item not in ITEMS or confirmed is not True
            or type(original) is not int or not 0 <= original <= 100):
        raise RuntimeError('Reset wymaga wybrania akcesorium i potwierdzenia.')
    current = read(cloud, model)
    selected = next((x for x in current['items'] if x['id'] == item), None)
    if not selected or not current['reset_available']:
        raise RuntimeError('Reset akcesorium jest niedostępny. Odczytaj ponownie po zakończeniu zadania.')
    if selected['remaining'] != original:
        raise RuntimeError('Stan akcesorium zmienił się. Odczytaj ponownie i ponownie potwierdź reset.')
    service = ITEMS[item][1]
    try:
        result = cloud.send('action', {'did': str(cloud.device_id), 'siid': service, 'aiid': 1, 'in': []}, retry_count=0)
        if not isinstance(result, dict) or result.get('code') != 0:
            raise RuntimeError()
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            fresh = read(cloud, model)
            if any(x['id'] == item and x['remaining'] == 100 for x in fresh['items']):
                break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError('Nie potwierdzono resetu licznika. Licznik mógł zostać zresetowany. '
                           'Użyj Odczytaj ponownie. Polecenie nie zostało powtórzone automatycznie.') from None
    return {'accessories': fresh, 'message': 'Zresetowano licznik: ' + ITEMS[item][0] + '. Pozostało 100 procent.'}

"""Set voice volume; play one sample only after a verified change."""
import time
from .floor_settings import properties
from .model_features import SETTINGS_MODELS

FIELDS = {'volume': (7, 1), 'language': (7, 2)}
NOTE = ('Przesuwanie suwaka nie zmienia głośności robota. Zastosuj lub OK zapisuje zmienioną wartość '
        'i odtwarza próbkę przy nowej głośności. Zastosuj pozostawia okno otwarte, OK je zamyka. '
        'Ponowny zapis bez zmiany głośności nie odtwarza próbki. '
        'Wybór innego pakietu głosowego nie jest jeszcze dostępny.')


def valid(value):
    return type(value) is int and 0 <= value <= 100


def unavailable(note):
    return dict(values={}, language=None, note=note)


def read(cloud, model):
    if model not in SETTINGS_MODELS:
        return unavailable('Ustawienia głosu nie zostały udostępnione dla tego modelu.')
    raw = properties(cloud, FIELDS, model=model)
    language = raw['language']
    if not isinstance(language, str) or not language.isascii() or not language.isalpha() or not 2 <= len(language) <= 5:
        language = None
    values = {'volume': raw['volume']} if valid(raw['volume']) else {}
    note = NOTE + ('\nNie udało się odczytać głośności.' if not values else '')
    return dict(values=values, language=language, note=note)


def prepare(cloud, model, changes, original):
    if (not isinstance(changes, dict) or not isinstance(original, dict) or set(changes) - {'volume'}
            or any(not valid(value) for value in changes.values())):
        raise RuntimeError('Niepoprawna głośność. Dozwolony zakres to 0–100 procent.')
    current = read(cloud, model)
    if changes:
        value = current['values'].get('volume')
        if not valid(value) or not valid(original.get('volume')):
            raise RuntimeError('Nie odczytano głośności. Użyj Odczytaj ponownie.')
        if value not in (original['volume'], changes['volume']):
            raise RuntimeError('Głośność zmieniła się poza oknem. Użyj Odczytaj ponownie.')
    return current


def apply(cloud, model, changes, original):
    current = prepare(cloud, model, changes, original)
    desired = changes.get('volume')
    if desired is None or current['values'].get('volume') == desired:
        return {'voice_settings': current, 'message': 'Głośność nie wymaga zmiany.'}
    try:
        response = cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=7, piid=1, value=desired)], retry_count=0)
        if (not isinstance(response, list) or len(response) != 1 or not isinstance(response[0], dict)
                or response[0].get('code') != 0 or response[0].get('siid') != 7 or response[0].get('piid') != 1):
            raise RuntimeError()
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            current = read(cloud, model)
            if current['values'].get('volume') == desired:
                break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError('Nie potwierdzono zapisu głośności. Wartość mogła zostać zmieniona. '
                           'Użyj Odczytaj ponownie. Nie odtworzono próbki i nie ponowiono zapisu automatycznie.') from None
    warning = None
    try:
        response = cloud.send('action', dict(did=str(cloud.device_id), siid=7, aiid=2, **{'in': []}), retry_count=0)
        if not isinstance(response, dict) or response.get('code') != 0:
            raise RuntimeError()
    except Exception:
        warning = 'Głośność zapisana, ale nie potwierdzono odtworzenia próbki. Polecenie dźwięku nie zostało ponowione.'
    result = {'voice_settings': current, 'message': f'Zapisano głośność {desired} procent.'}
    if warning:
        result['voice_warning'] = warning
        result['message'] += ' ' + warning
    return result

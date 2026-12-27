"""SideReach/MopExtend preferences using isolated auto-switch patches."""
import json
import time
from .floor_settings import properties
from .model_support import COMMON_SETTINGS_MODELS, IDLE_STATES
from .model_features import L10S_ULTRA

FIELDS = {'switches': (4, 50), 'task': (4, 7), 'error': (2, 2), 'state': (2, 1), 'base': (4, 25)}
SWITCHES = {'side': 'SbrushExtrSwitch', 'mop': 'MopExtrSwitch', 'frequency': 'ExtrFreq',
            'gaps': 'LacuneMopScalable', 'furniture': 'MopScalable2'}
LABELS = {'side': 'SideReach kierowane AI — wysuwanie szczotki bocznej',
          'mop': 'MopExtend kierowane AI — wysuwanie mopa', 'frequency': 'Częstotliwość wysuwania',
          'gaps': 'Rozszerzone czyszczenie szczelin (opcja dodatkowa)',
          'furniture': 'Mopowanie pod meblami (opcja dodatkowa)'}
FREQUENCIES = [(7, 'Standardowa', 'Według opisu Dreame: wysuwanie raz w tygodniu podczas pełnego sprzątania.'),
               (1, 'Inteligentna', 'Robot dobiera wysuwanie zależnie od sytuacji, równoważąc dokładność i czas pracy.'),
               (2, 'Wysoka', 'Wysuwanie przy każdym sprzątaniu w odpowiednich miejscach. Nie oznacza stale wysuniętego ramienia.')]


def unavailable(note):
    return dict(values={}, editable=False, note=note)


def read(cloud, model):
    if model == L10S_ULTRA:
        return unavailable('L10s Ultra nie obsługuje wysuwania szczotki bocznej SideReach ani mopa MopExtend.')
    if model not in COMMON_SETTINGS_MODELS:
        return unavailable('Ustawienia SideReach i MopExtend nie zostały udostępnione dla tego modelu.')
    raw = properties(cloud, FIELDS, model=model)
    try:
        items = json.loads(raw['switches']) if isinstance(raw['switches'], str) else raw['switches']
        switches = {x['k']: x.get('v') for x in items if isinstance(x, dict) and 'k' in x} if isinstance(items, list) else {}
    except (ValueError, TypeError):
        switches = {}
    values = {}
    for key, name in SWITCHES.items():
        value = switches.get(name)
        if type(value) is int and value in ((7, 1, 2) if key == 'frequency' else (0, 1)):
            values[key] = value
    ready = (type(raw['task']) is int and raw['task'] == 0 and type(raw['error']) is int
             and raw['error'] == 0 and type(raw['state']) is int and raw['state'] in IDLE_STATES
             and type(raw['base']) is int and raw['base'] in (0, 2))
    notes = [
        'Zastosuj i OK zapisują zmiany w robocie. Sam wybór opcji nie uruchamia wysuwania.',
        'SideReach wysuwa szczotkę boczną; MopExtend wysuwa mop. Obrót szczotki na dywanie jest osobnym ustawieniem.',
        'Dostępna jest jedna częstotliwość wysuwania. Oddzielna częstotliwość szczotki bocznej nie została potwierdzona.',
        'Opcje dodatkowe: szczeliny i mopowanie pod meblami mogą być niewidoczne w Dreame Home. Ich odpowiedników w aplikacji X40 nie potwierdziliśmy.',
        'Opcje dodatkowe wymagają włączonego MopExtend. Jego wyłączenie nie kasuje zapisanych preferencji.'
    ]
    if not ready:
        notes.append('Edycja niedostępna: robot ma zadanie, trwa pranie, zgłasza błąd lub nie odczytano gotowości. Odczytaj ponownie po zakończeniu czynności.')
    missing = [label for key, label in LABELS.items() if key not in values]
    if missing:
        notes.append('Brak poprawnego odczytu: ' + ', '.join(missing) + '.')
    return dict(values=values, editable=ready, note='\n'.join(notes))


def prepare(cloud, model, changes, original):
    if not isinstance(changes, dict) or not isinstance(original, dict):
        raise RuntimeError('Niepoprawne ustawienia SideReach lub MopExtend.')
    for key, value in changes.items():
        if key not in SWITCHES or type(value) is not int or value not in ((7, 1, 2) if key == 'frequency' else (0, 1)):
            raise RuntimeError('Niepoprawna wartość ustawienia SideReach lub MopExtend.')
    current = read(cloud, model)
    if changes and not current['editable']:
        raise RuntimeError('Robot nie jest gotowy do zmiany ustawień SideReach lub MopExtend. Odczytaj ponownie.')
    for key, value in changes.items():
        if key not in current['values'] or key not in original:
            raise RuntimeError('Ustawienie wysuwania niedostępne. Odczytaj ponownie.')
        if current['values'][key] not in (original[key], value):
            raise RuntimeError('Ustawienia wysuwania zmieniły się poza oknem. Odczytaj ponownie.')
    if changes.keys() & {'gaps', 'furniture'}:
        if changes.get('mop', current['values'].get('mop')) != 1:
            raise RuntimeError('Opcje dodatkowe wymagają włączonego MopExtend.')
        if 'mop' not in changes and original.get('mop') != current['values'].get('mop'):
            raise RuntimeError('Ustawienie MopExtend zmieniło się poza oknem. Odczytaj ponownie.')
    return current


def apply(cloud, model, changes, original):
    current = prepare(cloud, model, changes, original)
    try:
        # Enable the parent before applying its dependent options.
        order = ('side', 'mop', 'frequency', 'gaps', 'furniture')
        for key in order:
            if key not in changes or current['values'][key] == changes[key]:
                continue
            value = json.dumps({'k': SWITCHES[key], 'v': changes[key]}, separators=(',', ':'))
            result = cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=4, piid=50, value=value)], retry_count=0)
            if (not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict)
                    or result[0].get('code') != 0 or result[0].get('siid') != 4 or result[0].get('piid') != 50):
                raise RuntimeError()
        expected = dict(changes)
        if changes.keys() & {'gaps', 'furniture'}:
            expected['mop'] = 1
        confirmed = current
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            confirmed = read(cloud, model)
            if all(confirmed['values'].get(key) == value for key, value in expected.items()):
                break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError('Nie potwierdzono całego zapisu ustawień SideReach lub MopExtend. Część ustawień mogła zostać zmieniona. Użyj Odczytaj ponownie.') from None
    return {'extend_settings': confirmed, 'message': 'Zapisano i sprawdzono ustawienia SideReach i MopExtend.'}

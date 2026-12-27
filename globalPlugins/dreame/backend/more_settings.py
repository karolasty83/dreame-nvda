"""Schedules and switches, plus separately invoked maintenance actions."""
import copy
import json
import re
import time
from .floor_settings import properties
from .model_features import SETTINGS_MODELS, L10S_ULTRA, filter_values
from .model_support import IDLE_STATES

FIELDS = {'dnd_tasks': (5, 4), 'peak': (3, 3), 'resume': (4, 11), 'child_lock': (4, 27),
          'dnd_no_resume': (28, 14), 'dnd_no_empty': (28, 15), 'dnd_quiet': (28, 16),
          'task': (4, 7), 'state': (2, 1), 'error': (2, 2), 'base': (4, 25), 'drain': (4, 60)}
DND = {'dnd_enabled', 'dnd_start', 'dnd_end'}
PEAK = {'peak_enabled', 'peak_start', 'peak_end'}
FLAGS = {'resume', 'child_lock', 'dnd_no_resume', 'dnd_no_empty', 'dnd_quiet'}
TIMES = {'dnd_start', 'dnd_end', 'peak_start', 'peak_end'}
NOTE = ('Zastosuj i OK zapisują ustawienia ze wszystkich zakładek. '
        'Nie przeszkadzać może blokować wznowienie sprzątania i automatyczne opróżnianie w podanych godzinach. '
        'Godziny ładowania poza szczytem ustaw zgodnie ze swoją taryfą. '
        'Przyciski konserwacji działają od razu, niezależnie od Zastosuj i OK. '
        'Opróżnienie zbiornika robota wymaga potwierdzenia i gotowości robota w stacji.')


def valid_time(value):
    return isinstance(value, str) and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value) is not None


def binary(value):
    return type(value) in (int, bool) and value in (0, 1)


def decoded(value):
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        return None


def unavailable(note):
    return dict(values={}, editable=False, drain_available=False, locate_available=False, note=note)


def read(cloud, model):
    if model not in SETTINGS_MODELS:
        return unavailable('Więcej funkcji nie zostało udostępnione dla tego modelu.')
    raw = properties(cloud, FIELDS, model=model)
    tasks = decoded(raw['dnd_tasks'])
    peak = decoded(raw['peak'])
    values = {}
    if (isinstance(tasks, list) and tasks and all(isinstance(x, dict) for x in tasks)
            and type(tasks[0].get('id')) is int and binary(tasks[0].get('en'))
            and valid_time(tasks[0].get('st')) and valid_time(tasks[0].get('et'))
            and tasks[0]['st'] != tasks[0]['et']):
        values.update(dnd_enabled=int(tasks[0]['en']), dnd_start=tasks[0]['st'], dnd_end=tasks[0]['et'])
    if (isinstance(peak, dict) and binary(peak.get('enable')) and valid_time(peak.get('startTime'))
            and valid_time(peak.get('endTime')) and peak['startTime'] != peak['endTime']):
        values.update(peak_enabled=int(peak['enable']), peak_start=peak['startTime'], peak_end=peak['endTime'])
    for key in FLAGS:
        if binary(raw[key]):
            values[key] = int(raw[key])
    values = filter_values(model, 'more', values)
    ready = (type(raw['task']) is int and raw['task'] == 0 and type(raw['error']) is int
             and raw['error'] == 0 and type(raw['state']) is int and raw['state'] in IDLE_STATES)
    # Status 2 is a completed successful drain; it must not permanently hide
    # the action after the robot has finished. Status 1 remains busy.
    drain_ready = (model != L10S_ULTRA and ready and raw['state'] in (6, 13)
                   and type(raw['base']) is int and raw['base'] == 0
                   and type(raw['drain']) is int and raw['drain'] in (0, 2))
    notes = [NOTE]
    if 'dnd_enabled' not in values:
        notes.append('Nie odczytano poprawnego harmonogramu Nie przeszkadzać; jego edycja jest niedostępna.')
    elif len(tasks) > 1:
        notes.append('Edycja Nie przeszkadzać dotyczy pierwszego przedziału. Pozostałe przedziały pozostają zachowane.')
    if 'peak_enabled' not in values:
        notes.append('Nie odczytano poprawnego ustawienia ładowania poza szczytem.')
    if not ready:
        notes.append('Edycja ustawień niedostępna: robot ma zadanie, błąd lub nie odczytano gotowości.')
    if not drain_ready:
        notes.append('Opróżnianie niedostępne: wymagane są gotowość w stacji oraz brak zadania, prania i odpompowania.')
    return dict(values=values, editable=ready, drain_available=drain_ready, locate_available=True,
                note='\n'.join(notes), dnd_tasks=tasks, peak_config=peak)


def prepare(cloud, model, changes, original):
    if not isinstance(changes, dict) or not isinstance(original, dict) or set(changes) - (DND | PEAK | FLAGS):
        raise RuntimeError('Niepoprawne ustawienia Więcej funkcji.')
    for key, value in changes.items():
        if (key in TIMES and not valid_time(value)) or (key not in TIMES and (type(value) is not int or value not in (0, 1))):
            raise RuntimeError('Niepoprawna wartość. Godziny podaj w formacie HH:MM, od 00:00 do 23:59.')
    current = read(cloud, model)
    if changes and not current['editable']:
        raise RuntimeError('Robot nie jest gotowy do zmiany ustawień. Odczytaj ponownie po zakończeniu zadania.')
    for key, value in changes.items():
        if key not in current['values'] or key not in original:
            raise RuntimeError('Ustawienie jest niedostępne. Użyj Odczytaj ponownie.')
        if current['values'][key] not in (original[key], value):
            raise RuntimeError('Ustawienia zmieniły się poza oknem. Użyj Odczytaj ponownie.')
    final = dict(current['values'], **changes)
    for keys, snapshot, original_key, prefix in ((DND, 'dnd_tasks', '_dnd_tasks', 'dnd'),
                                               (PEAK, 'peak_config', '_peak_config', 'peak')):
        if changes.keys() & keys:
            if current.get(snapshot) != original.get(original_key):
                # Whole-object writes must not overwrite another app's schedule edits.
                raise RuntimeError('Harmonogram zmienił się poza oknem. Użyj Odczytaj ponownie.')
            if final[prefix + '_start'] == final[prefix + '_end']:
                raise RuntimeError('Początek i koniec przedziału muszą być różne.')
    if changes.keys() & {'dnd_no_resume', 'dnd_no_empty', 'dnd_quiet'}:
        if final.get('dnd_enabled') != 1:
            raise RuntimeError('Dodatkowe opcje wymagają włączonego Nie przeszkadzać.')
        if 'dnd_enabled' not in changes and original.get('dnd_enabled') != current['values'].get('dnd_enabled'):
            raise RuntimeError('Nie przeszkadzać zmieniło się poza oknem. Odczytaj ponownie.')
    return current, final


def apply(cloud, model, changes, original):
    current, final = prepare(cloud, model, changes, original)
    operations = []
    for keys, field in ((DND, 'dnd_tasks'), (PEAK, 'peak')):
        if changes.keys() & keys and any(current['values'][key] != final[key] for key in changes.keys() & keys):
            if field == 'dnd_tasks':
                payload = copy.deepcopy(current['dnd_tasks'])
                payload[0].update(en=bool(final['dnd_enabled']), st=final['dnd_start'], et=final['dnd_end'])
            else:
                payload = dict(current['peak_config'], enable=bool(final['peak_enabled']),
                               startTime=final['peak_start'], endTime=final['peak_end'])
            operations.append((field, json.dumps(payload, separators=(',', ':'))))
    for key in sorted(FLAGS):
        if key in changes and final[key] != current['values'][key]:
            operations.append((key, final[key]))
    try:
        for key, value in operations:
            service, prop = FIELDS[key]
            result = cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=service, piid=prop, value=value)], retry_count=0)
            if (not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict)
                    or result[0].get('code') != 0 or result[0].get('siid') != service or result[0].get('piid') != prop):
                raise RuntimeError()
        expected = dict(changes)
        if changes.keys() & {"dnd_no_resume", "dnd_no_empty", "dnd_quiet"}:
            expected["dnd_enabled"] = 1
        for keys in (DND, PEAK):
            if changes.keys() & keys:
                expected.update({key: final[key] for key in keys})
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            confirmed = read(cloud, model)
            if all(confirmed['values'].get(key) == value for key, value in expected.items()):
                # Also confirm untouched metadata in the objects we rewrote.
                for field, value in operations:
                    if field in ('dnd_tasks', 'peak') and confirmed.get('dnd_tasks' if field == 'dnd_tasks' else 'peak_config') != json.loads(value):
                        break
                else:
                    break
        else:
            raise RuntimeError()
    except Exception:
        raise RuntimeError('Nie potwierdzono całego zapisu Więcej funkcji. Część ustawień mogła zostać zmieniona. Użyj Odczytaj ponownie.') from None
    return {'more_settings': confirmed, 'message': 'Zapisano i sprawdzono ustawienia Więcej funkcji.'}


def perform(cloud, model, operation, confirmed=False):
    if operation not in ('locate', 'empty_robot_tank') or model not in SETTINGS_MODELS:
        raise RuntimeError('Nieobsługiwane polecenie konserwacji.')
    if operation == 'empty_robot_tank' and confirmed is not True:
        raise RuntimeError('Opróżnienie zbiornika robota wymaga potwierdzenia.')
    current = read(cloud, model)
    if operation == 'empty_robot_tank' and not current['drain_available']:
        raise RuntimeError('Robot nie jest gotowy do opróżnienia zbiornika. Odczytaj ponownie i zaczekaj na zakończenie czynności w stacji.')
    command = (dict(siid=7, aiid=1, **{'in': []}) if operation == 'locate' else
               dict(siid=4, aiid=4, **{'in': [dict(piid=10, value='7,1')]}))
    try:
        result = cloud.send('action', dict(did=str(cloud.device_id), **command), retry_count=0)
        if not isinstance(result, dict) or result.get('code') != 0:
            raise RuntimeError()
    except Exception:
        raise RuntimeError('Nie potwierdzono polecenia konserwacji. Mogło zostać wykonane. Odczytaj ponownie. Polecenie nie zostało ponowione automatycznie.') from None
    message = ('Robot potwierdził polecenie lokalizacji. Powinien odtworzyć komunikat.' if operation == 'locate' else
               'Robot potwierdził polecenie opróżnienia swojego zbiornika wody. Poczekaj na zakończenie czynności.')
    status = {'drain_available': False if operation == 'empty_robot_tank' else current['drain_available'],
              'locate_available': current['locate_available']}
    return {'more_action_status': status, 'message': message}

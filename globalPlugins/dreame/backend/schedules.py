"""Dreame schedule property 8.2; preserve opaque records verbatim.

Packed parameters follow TA2k/ioBroker.dreame lib/schedule.js and its test
vectors. L10s uses the common task layout with its own parameter limits;
its schedule writes have only been tested in simulation.
Deletion uses action 8.1 with a STRING id (foXaCe/dreame-vacuum#79),
always verified against property 8.2. An integer id may be silently ignored.
"""
import re
import time
from .model_support import COMMON_SETTINGS_MODELS
from .model_features import L10S_ULTRA

SCHEDULE_MODELS = COMMON_SETTINGS_MODELS | {L10S_ULTRA}
L10S_ROUTES = {1: 'Standardowy', 2: 'Zagęszczony'}

MODES = {0: 'Odkurzanie', 1: 'Mopowanie', 2: 'Odkurzanie i mopowanie', 3: 'Odkurzanie, potem mopowanie'}
SUCTION = ['Cicha', 'Standardowa', 'Silna', 'Turbo']
ROUTES = {1: 'Standardowy', 2: 'Intensywny', 3: 'Głęboki', 4: 'Szybki'}
# CleanGenius low byte: bit 7, quality in bits 4..5, mode in bits 0..3.
# Source: malard/node-dreame src/spec/schedule-props.ts (r2532a capture).
GENIUS_CONFIGS = {146: (2, 1), 148: (3, 1), 162: (2, 2), 164: (3, 2)}
DAYS = ['niedziela', 'poniedziałek', 'wtorek', 'środa', 'czwartek', 'piątek', 'sobota']


def parse(raw, room_snapshot=None):
    tasks = []
    for record in raw.split(';'):
        if not record:
            continue
        fields = record.split('-')
        task = {'raw': record, 'id': None, 'label': 'Nierozpoznane zadanie: ' + record}
        if len(fields) == 9 and fields[0].isdecimal() and re.fullmatch(r'[0-2]\d:[0-5]\d', fields[2]) and int(fields[2][:2]) < 24:
            identifier, status, clock, days, once, map_id, water, packed, segments = fields
            task.update(id=int(identifier), status=status, time=clock, days=days, once=once == '0')
            state = {'0': 'wyłączone', '1': 'włączone', '2': 'włączone', '3': 'nieprawidłowe'}.get(status, 'nieznany stan')
            repeat = ('jednorazowo' if once == '0' else
                      'codziennie' if days == '1111111' else
                      ', '.join(DAYS[i] for i, value in enumerate(days) if value == '1') if re.fullmatch('[01]{7}', days) else 'nieznane powtarzanie')
            identifiers = [int(value) & 255 for value in segments.split(',') if value.isdecimal()] if segments != '0' else []
            task.update(map_id=int(map_id) if map_id.isdecimal() else None, room_ids=identifiers)
            names = {}
            # Segment identifiers can repeat between floors. Resolve only on the
            # map recorded in this task, never against a different active map.
            if room_snapshot and task['map_id'] == room_snapshot.get('map_id'):
                names = {room['id']: room['name'] for room in room_snapshot.get('rooms', [])}
            scope = 'cały dom' if segments == '0' else (
                ('pomieszczenie: ' if len(identifiers) == 1 else 'pomieszczenia: ') +
                ', '.join(names.get(identifier) or f'Pomieszczenie numer {identifier}' for identifier in identifiers))
            detail = ''
            if packed.isdecimal() and int(packed) in GENIUS_CONFIGS:
                mode, intensity = GENIUS_CONFIGS[int(packed)]
                task.update(profile='genius', mode=mode, intensity=intensity)
                detail = ', CleanGenius, ' + ('rutynowe' if intensity == 1 else 'dokładne') + ', ' + MODES[mode]
            elif segments == '0' and packed.isdecimal():
                word = int(packed)
                mode = {1: 0, 2: 2, 3: 1, 4: 3}.get((word >> 4) & 15)
                if mode is not None and (word >> 8) & 65535 == 0xC000:
                    detail = ', ' + MODES[mode]
                elif word:
                    scope = 'skrót lub inne ustawienia'
            task['label'] = f'{clock}, {state}, {repeat or "brak dni"}, {scope}{detail}, zadanie {identifier}'
        tasks.append(task)
    return tasks


def with_room_names(cloud, data):
    if not any(task.get('room_ids') for task in data['tasks']):
        return data
    try:
        from .rooms import read_rooms
        snapshot = read_rooms(cloud)
        return dict(data, tasks=parse(data['raw'], snapshot))
    except Exception:
        # Missing/other-floor map must not hide tasks or block their deletion.
        return data


def read(cloud, model=None, resolve_names=True):
    response = cloud.send('get_properties', [dict(did=str(cloud.device_id), siid=8, piid=p) for p in (1, 2)], retry_count=0)
    values = {item.get('piid'): item.get('value') for item in response or []
              if isinstance(item, dict) and item.get('siid') == 8 and item.get('code') == 0}
    raw = values.get(2)
    if not isinstance(raw, str):
        raise RuntimeError('Nie udało się odczytać harmonogramu. Nie uznano go za pusty.')
    tasks = parse(raw)
    ids = [task['id'] for task in tasks]
    data = {'raw': raw, 'tasks': tasks, 'timezone': values.get(1) or 'strefa robota',
            'editable': model in SCHEDULE_MODELS and None not in ids and len(ids) == len(set(ids))}
    return with_room_names(cloud, data) if resolve_names else data


def genius_supported(cloud, model):
    if model not in COMMON_SETTINGS_MODELS:
        return False
    from .cleaning import auto_settings
    response = cloud.send('get_properties', [dict(did=str(cloud.device_id), siid=s, piid=p)
                          for s, p in ((4, 50), (28, 5))], retry_count=0)
    values = {(item.get('siid'), item.get('piid')): item.get('value')
              for item in response or [] if isinstance(item, dict) and item.get('code') == 0}
    mode = values.get((28, 5))
    return 'SmartHost' in auto_settings(values.get((4, 50))) and type(mode) is int and mode >= 0


def options(cloud, model):
    if model not in SCHEDULE_MODELS:
        raise RuntimeError('Tworzenie harmonogramu nie zostało jeszcze sprawdzone dla tego modelu.')
    from .rooms import read_rooms
    try:
        rooms = read_rooms(cloud)
    except Exception:
        rooms = {'rooms': [], 'map_id': None}
    try:
        genius = genius_supported(cloud, model)
    except Exception:
        genius = False
    result = {'rooms': rooms.get('rooms', []), 'map_id': rooms.get('map_id'), 'genius_supported': genius}
    if model == L10S_ULTRA:
        result.update(model=model, legacy_l10s=True, genius_supported=False)
    return result


def number(plan, key, low, high):
    value = plan.get(key)
    if type(value) is not int or not low <= value <= high:
        raise RuntimeError('Nieprawidłowy parametr zadania: ' + key)
    return value


def encode(identifier, plan, model=None):
    clock = plan.get('time', '')
    if not isinstance(clock, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', clock):
        raise RuntimeError('Podaj godzinę w formacie GG:MM.')
    days = plan.get('days')
    if not isinstance(days, str) or not re.fullmatch('[01]{7}', days):
        raise RuntimeError('Nieprawidłowe dni zadania.')
    if type(plan.get('enabled')) is not bool or type(plan.get('once')) is not bool:
        raise RuntimeError('Nieprawidłowy stan lub powtarzanie zadania.')
    if not plan['once'] and '1' not in days:
        raise RuntimeError('Wybierz przynajmniej jeden dzień tygodnia.')
    days = '0000000' if plan['once'] else days
    scope = plan.get('scope')
    if scope == 'rooms':
        rooms = plan.get('rooms')
        if not isinstance(rooms, list) or not rooms or any(type(r) is not int or not 1 <= r <= 63 for r in rooms) or len(set(rooms)) != len(rooms):
            raise RuntimeError('Wybierz pomieszczenia bez powtórzeń.')
        map_id = number(plan, 'map_id', 1, 2147483647)
    elif scope == 'all':
        map_id = 0
    else:
        raise RuntimeError('Wybierz zakres sprzątania.')
    profile = plan.get('profile', 'custom')
    mode = number(plan, 'mode', 0, 3)
    legacy = model == L10S_ULTRA
    if legacy and (profile != 'custom' or mode not in (0, 1, 2)):
        raise RuntimeError('L10s Ultra nie obsługuje tego profilu lub rodzaju sprzątania.')
    if profile == 'genius':
        intensity = number(plan, 'intensity', 1, 2)
        if mode not in (2, 3):
            raise RuntimeError('CleanGenius obsługuje odkurzanie i mopowanie lub odkurzanie przed mopowaniem.')
        f6 = 0
        f7 = 128 | intensity << 4 | {2: 2, 3: 4}[mode]
        f8 = ','.join(str(room) for room in rooms) if scope == 'rooms' else '0'
    elif profile == 'custom':
        suction, cycles, water = (number(plan, *args) for args in
                                 [('suction', 0, 3), ('cycles', 1, 3), ('water', 1, 3 if legacy else 32)])
        if scope == 'all':
            route = number(plan, 'route', 1, 2 if legacy else 4)
            if legacy and mode == 0 and route != 1:
                raise RuntimeError('Dla samego odkurzania L10s Ultra nie udostępnia zagęszczonego przejazdu.')
            if not legacy and mode in (0, 2) and route not in (1, 4):
                raise RuntimeError('Ten rodzaj sprzątania obsługuje przejazd standardowy lub szybki.')
            f6 = water
            f7 = 0x00C00000 | cycles << 28 | suction << 24 | {0: 1, 1: 3, 2: 2, 3: 4}[mode] << 4 | route
            f8 = '0'
        else:
            if mode == 3:
                raise RuntimeError('Dla pomieszczeń nie potwierdzono odkurzania przed mopowaniem w harmonogramie.')
            f6, f7 = 0, 0
            f8 = ','.join(str(0x03001000 | water << 26 | mode << 20 | suction << 16 | cycles << 8 | room) for room in rooms)
    else:
        raise RuntimeError('Nieznany profil sprzątania.')
    return f'{identifier}-{int(plan["enabled"])}-{clock}-{days}-{int(not plan["once"])}-{map_id}-{f6}-{f7}-{f8}'


def checked(cloud, model, original):
    current = read(cloud, model, resolve_names=False)
    if not current['editable']:
        raise RuntimeError('Harmonogram można odczytać, ale jego zmiana nie jest dostępna.')
    if not isinstance(original, str) or original != current['raw']:
        raise RuntimeError('Harmonogram zmienił się. Odśwież listę i spróbuj ponownie.')
    return current


def decode(record, model=None):
    """Only expose records the editor can represent without losing parameters."""
    try:
        identifier, status, clock, days, repeat, map_id, water, packed, segments = record.split('-')
        if status not in ('0', '1', '2') or repeat not in ('0', '1'):
            raise ValueError()
        plan = dict(time=clock, enabled=status != '0', once=repeat == '0', days=days,
                    scope='all' if segments == '0' else 'rooms', profile='custom')
        word = int(packed)
        if word in GENIUS_CONFIGS:
            mode, intensity = GENIUS_CONFIGS[word]
            plan.update(profile='genius', mode=mode, intensity=intensity)
        elif segments == '0':
            plan.update(mode={1: 0, 2: 2, 3: 1, 4: 3}[(word >> 4) & 15],
                        suction=(word >> 24) & 15, cycles=word >> 28,
                        water=int(water), route=word & 15)
        else:
            words = [int(value) for value in segments.split(',')]
            # The current editor uses common parameters for all selected rooms.
            if len({value >> 8 for value in words}) != 1:
                raise RuntimeError('Zadanie ma różne parametry dla poszczególnych pomieszczeń. Ten formularz nie obsługuje jeszcze ich edycji.')
            first = words[0]
            plan.update(mode=(first >> 20) & 15, suction=(first >> 16) & 15,
                        cycles=(first >> 8) & 15, water=first >> 26, route=1)
        if plan['scope'] == 'rooms':
            plan.update(map_id=int(map_id), rooms=[int(value) & 255 for value in segments.split(',')])
        canonical = encode(int(identifier), plan, model).split('-')
        canonical[1] = status  # Firmware also uses 2 for an enabled task.
        if int(identifier) <= 0 or '-'.join(canonical) != record:
            raise ValueError()
        return plan
    except (ValueError, KeyError, TypeError):
        raise RuntimeError('Nie rozpoznano wszystkich ustawień tego zadania. Edycja nie jest dostępna; zadanie pozostawiono bez zmian.') from None


def task_for_edit(current, identifier, model):
    if type(identifier) is not int or identifier <= 0:
        raise RuntimeError('Nieprawidłowy numer zadania.')
    task = next((task for task in current['tasks'] if task['id'] == identifier), None)
    if task is None:
        raise RuntimeError('Nie znaleziono zadania. Odśwież listę.')
    return task, decode(task['raw'], model)


def edit_options(cloud, model, identifier, original):
    current = checked(cloud, model, original)
    task, plan = task_for_edit(current, identifier, model)
    available = options(cloud, model)
    validate_available(plan, available)
    return dict(available, plan=plan)


def validate_available(plan, available):
    if plan.get('profile') == 'genius' and not available.get('genius_supported'):
        raise RuntimeError('Robot nie udostępnił wymaganych ustawień CleanGenius. Odśwież formularz.')
    if plan['scope'] == 'rooms' and (plan['map_id'] != available['map_id']
            or not set(plan['rooms']) <= {room['id'] for room in available['rooms']}):
        raise RuntimeError('Mapa lub pomieszczenia zadania nie pasują do aktywnej mapy. Otwórz właściwą mapę i odśwież listę.')


def update_task(cloud, model, identifier, plan, original):
    if type(identifier) is not int or identifier <= 0 or not isinstance(plan, dict):
        raise RuntimeError('Nieprawidłowy numer lub ustawienia zadania.')
    replacement = encode(identifier, plan, model)
    current = checked(cloud, model, original)
    task, _ = task_for_edit(current, identifier, model)
    if plan.get('profile') == 'genius' or plan['scope'] == 'rooms':
        validate_available(plan, options(cloud, model))
        checked(cloud, model, original)
    if task['status'] == '2' and plan['enabled']:
        fields = replacement.split('-')
        fields[1] = '2'
        replacement = '-'.join(fields)
    if replacement == task['raw']:
        return {'schedules': with_room_names(cloud, current), 'message': 'Ustawienia zadania bez zmian.'}
    raw = ';'.join(replacement if record == task['raw'] else record for record in current['raw'].split(';'))
    try:
        cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=8, piid=2, value=raw)], retry_count=0)
    except Exception:
        pass
    return verified(cloud, model, lambda data: any(t['raw'] == replacement for t in data['tasks']),
                    'Zapisano zmiany zadania w robocie.', attempts=6)


def verified(cloud, model, predicate, message, attempts=3):
    for attempt in range(attempts):
        if attempt:
            time.sleep(1)
        try:
            data = read(cloud, model, resolve_names=False)
        except Exception:
            continue
        if predicate(data):
            return {'schedules': with_room_names(cloud, data), 'message': message}
    raise RuntimeError('Nie potwierdzono zmiany harmonogramu. Mogła zostać zapisana. Odśwież listę; polecenia nie powtórzono.')


def create(cloud, model, plan, original):
    if not isinstance(plan, dict):
        raise RuntimeError('Brak ustawień zadania.')
    # Validate before sending even a read request.
    encode(1, plan, model)
    current = checked(cloud, model, original)
    if plan.get('profile') == 'genius' and not genius_supported(cloud, model):
        raise RuntimeError('Robot nie udostępnił wymaganych ustawień CleanGenius. Odśwież formularz.')
    if plan['scope'] == 'rooms':
        available = options(cloud, model)
        if plan['map_id'] != available['map_id'] or not set(plan['rooms']) <= {r['id'] for r in available['rooms']}:
            raise RuntimeError('Mapa lub pomieszczenia zmieniły się. Otwórz formularz ponownie.')
    identifier = max((t['id'] for t in current['tasks']), default=0) + 1
    record = encode(identifier, plan, model)
    raw = current['raw'] + (';' if current['raw'] and not current['raw'].endswith(';') else '') + record
    try:
        cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=8, piid=2, value=raw)], retry_count=0)
    except Exception:
        # Lost acknowledgement does not prove failure; never send the write twice.
        pass
    return verified(cloud, model, lambda d: any(t['raw'] == record for t in d['tasks']), 'Zapisano zadanie w robocie.')


def delete(cloud, model, identifier, original, confirmed=False):
    if confirmed is not True or type(identifier) is not int:
        raise RuntimeError('Usunięcie zadania wymaga potwierdzenia.')
    current = checked(cloud, model, original)
    if not any(t['id'] == identifier for t in current['tasks']):
        raise RuntimeError('Nie znaleziono zadania. Odśwież listę.')
    try:
        cloud.send('action', dict(did=str(cloud.device_id), siid=8, aiid=1,
                   **{'in': [dict(piid=3, value=str(identifier))]}), retry_count=0)
    except Exception:
        pass
    return verified(cloud, model, lambda d: all(t['id'] != identifier for t in d['tasks']), 'Usunięto zadanie z robota.', attempts=6)


def set_enabled(cloud, model, identifier, enabled, original):
    if type(identifier) is not int or identifier <= 0 or type(enabled) is not bool:
        raise RuntimeError('Nieprawidłowy numer lub stan zadania.')
    current = checked(cloud, model, original)
    task = next((task for task in current['tasks'] if task['id'] == identifier), None)
    if task is None:
        raise RuntimeError('Nie znaleziono zadania. Odśwież listę.')
    if task.get('status') not in ('0', '1', '2'):
        raise RuntimeError('Robot oznaczył zadanie jako nieprawidłowe lub nierozpoznane. Nie można zmienić jego stanu.')
    message = 'Zadanie włączone.' if enabled else 'Zadanie wyłączone.'
    if (task['status'] in ('1', '2')) == enabled:
        return {'schedules': with_room_names(cloud, current), 'message': message}
    fields = task['raw'].split('-')
    fields[1] = '1' if enabled else '0'
    replacement = '-'.join(fields)
    raw = ';'.join(replacement if record == task['raw'] else record for record in current['raw'].split(';'))
    try:
        cloud.send('set_properties', [dict(did=str(cloud.device_id), siid=8, piid=2, value=raw)], retry_count=0)
    except Exception:
        pass
    return verified(cloud, model, lambda data: any(t['raw'] == replacement for t in data['tasks']), message, attempts=6)

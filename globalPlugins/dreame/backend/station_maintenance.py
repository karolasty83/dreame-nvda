"""Manual washboard cleaning on supported self-washing Gen 5 stations."""
from .floor_settings import properties
from .model_features import L10S_ULTRA
from .station_settings import SUPPORTED_MODELS


FIELDS = {
    'state': (2, 1), 'error': (2, 2), 'charging': (3, 2),
    'status': (4, 1), 'task': (4, 7), 'base': (4, 25), 'drain': (4, 60), 'auto_empty': (15, 5),
    'clean_water': (27, 1), 'dirty_water': (27, 2), 'washboard': (27, 27),
}


def unavailable(note):
    return dict(can_start=False, can_finish=False, note=note)


def read(cloud, model):
    if model not in SUPPORTED_MODELS or model == L10S_ULTRA:
        return unavailable('Ręczne czyszczenie podstawy jest niedostępne dla tego modelu.')
    try:
        values = properties(cloud, FIELDS, model=model)
    except Exception:
        return unavailable('Nie udało się odczytać stanu podstawy. Użyj Odśwież stan podstawy.')
    state, task, base = values['state'], values['task'], values['base']
    if any(type(value) is not int for value in (state, task, base, values['error'])):
        return unavailable('Robot nie udostępnił pełnego stanu potrzebnego do czyszczenia podstawy.')
    washboard = values['washboard']
    active = task == 27 or state == 30 or (type(washboard) is int and washboard == 1)
    ready = (values['error'] == 0 and values['drain'] != 1 and values['auto_empty'] not in (1, 3)
             and values['status'] not in (15, 1501))
    if active:
        return dict(can_start=False, can_finish=ready and task in (0, 27) and state not in (5, 28),
                    note='Tryb czyszczenia podstawy jest aktywny. Oczyść podstawę ręcznie, potem wybierz Zakończ i wróć do stacji.')
    charging = values['charging']
    docked = (type(charging) is int and charging in (1, 3)) or state in (6, 13)
    if not (ready and docked and task == 0 and base == 0 and state in (0, 2, 6, 13, 29)):
        return unavailable('Rozpoczęcie wymaga robota w stacji, bez zadania, błędu i trwającej czynności stacji.')
    if values['clean_water'] in (1, 2) or values['dirty_water'] == 1:
        return unavailable('Sprawdź czystą wodę i zbiornik brudnej wody przed rozpoczęciem czyszczenia podstawy.')
    return dict(can_start=True, can_finish=False,
                note='Robot jest gotowy. Po rozpoczęciu poczekaj, aż wyjedzie ze stacji, i oczyść podstawę ręcznie.')


def perform(cloud, model, operation):
    if operation not in ('status', 'start', 'finish'):
        raise RuntimeError('Nieznana czynność czyszczenia podstawy.')
    current = read(cloud, model)
    if operation == 'status':
        return dict(station_maintenance=current, message=current['note'])
    if operation == 'start':
        if not current['can_start']:
            raise RuntimeError(current['note'])
        # Tasshack start_station_cleaning: START_WASHING with parameter 5,1.
        service, action = 4, 4
        inputs = [dict(piid=10, value='5,1')]
        message = 'Stacja przyjęła polecenie rozpoczęcia czyszczenia podstawy.'
    else:
        if not current['can_finish']:
            raise RuntimeError('Robot nie zgłasza gotowości do zakończenia czyszczenia podstawy. Odśwież stan podstawy.')
        # CHARGE leaves the maintenance mode and sends the robot back to the dock.
        service, action, inputs = 3, 1, []
        message = 'Robot przyjął polecenie zakończenia i powrotu do stacji.'
    try:
        response = cloud.send('action', {'did': str(cloud.device_id), 'siid': service,
                                        'aiid': action, 'in': inputs}, retry_count=0)
    except Exception:
        response = None
    if not isinstance(response, dict) or response.get('code') != 0:
        raise RuntimeError('Brak potwierdzenia polecenia. Odśwież stan podstawy przed ponowieniem.')
    updated = read(cloud, model)
    # The first read can still show the previous state while the robot moves.
    updated['can_start'] = False
    if operation == 'finish' or not updated['can_finish']:
        updated = unavailable('Polecenie przyjęte. Użyj Odśwież stan podstawy, aby sprawdzić postęp.')
    return dict(station_maintenance=updated, message=message)

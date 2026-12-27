"""Lifetime counters reported by the robot (SIID 12), without modifying them."""
from datetime import datetime
import math

FIELDS = {'first_cleaning': 1, 'minutes': 2, 'count': 3, 'area': 4}


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def read(cloud):
    response = cloud.send('get_properties', [
        {'did': str(cloud.device_id), 'siid': 12, 'piid': prop}
        for prop in FIELDS.values()], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError('Nie udało się odczytać statystyk robota. Spróbuj ponownie.')
    values = {item.get('piid'): item.get('value') for item in response
              if isinstance(item, dict) and item.get('siid') == 12 and item.get('code') == 0}
    missing = 'Brak danych z robota'
    area, minutes, count, stamp = (values.get(FIELDS[key]) for key in ('area', 'minutes', 'count', 'first_cleaning'))
    area_text = f'{area:g}'.replace('.', ',') + ' m²' if number(area) else missing
    count_text = str(count) if type(count) is int and count >= 0 else missing
    time_text = missing
    if number(minutes):
        if minutes == int(minutes):
            hours, rest = divmod(int(minutes), 60)
            time_text = f'{hours} godz. {rest} min ({int(minutes)} min łącznie)'
        else:
            time_text = f'{minutes:g}'.replace('.', ',') + ' min'
    date_text = missing
    if number(stamp) and stamp > 0:
        try:
            date_text = datetime.fromtimestamp(stamp).strftime('%d.%m.%Y, %H:%M')
        except (ValueError, OverflowError, OSError):
            pass
    lines = [
        'Łącznie posprzątano: ' + area_text,
        'Liczba cykli: ' + count_text,
        'Łączny czas sprzątania: ' + time_text,
        'Pierwsze sprzątanie: ' + date_text,
    ]
    return {'read_at': datetime.now().strftime('%d.%m.%Y, %H:%M:%S'), 'lines': lines}

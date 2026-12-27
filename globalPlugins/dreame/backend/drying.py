"""Estimate remaining mop drying time from one device snapshot."""
import json
import math
from .model_features import SETTINGS_MODELS, L10S_ULTRA


def remaining_report(values, model):
    unavailable = 'Pozostały czas suszenia: brak danych'
    if (model not in SETTINGS_MODELS or type(values.get((4, 25))) is not int
            or values.get((4, 25)) != 2):
        return unavailable
    hours = values.get((4, 40))
    progress = values.get((4, 64))
    silent = values.get((28, 27))
    if model == L10S_ULTRA and type(hours) is int and hours in (2, 3, 4) and progress is None:
        return (f'Ustawiony czas suszenia: {hours} godz. '
                'Pozostały czas: brak odczytu postępu suszenia z robota')
    # L10s has neither silent nor smart drying capability. Its missing silent
    # property is not a failed read of a feature supported by X40.
    if model == L10S_ULTRA and silent is None:
        silent = 0
    try:
        switches = values.get((4, 50))
        switches = json.loads(switches) if isinstance(switches, str) else switches
        smart = next((x.get('v') for x in switches if isinstance(x, dict)
                      and x.get('k') == 'SmartDrying'), None) if isinstance(switches, list) else None
    except (TypeError, ValueError):
        return unavailable
    if model == L10S_ULTRA and smart is None:
        smart = 0
    # Silent/smart modes can use a different duration; do not apply the normal
    # 2/3/4-hour setting to them, or assume missing flags mean disabled.
    if (type(hours) is not int or hours not in (2, 3, 4)
            or type(progress) not in (int, float) or not 0 <= progress <= 100
            or not math.isfinite(progress)
            or type(silent) not in (int, bool) or silent != 0
            or type(smart) not in (int, bool) or smart != 0):
        return unavailable
    minutes = math.ceil(hours * 60 * (100 - progress) / 100)
    if minutes == 0:
        return 'Suszenie mopów dobiega końca'
    unit = 'minuty' if minutes == 1 else 'minut'
    return f'Pozostało około {minutes} {unit} suszenia mopów'

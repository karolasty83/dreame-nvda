"""Settings-only profiles. Do not use these to enable cleaning/task protocols."""
from .model_support import COMMON_SETTINGS_MODELS

L10S_ULTRA = 'dreame.vacuum.r2228o'
SETTINGS_MODELS = COMMON_SETTINGS_MODELS | {L10S_ULTRA}
L10S_OPTIONS = {
    'station': {'auto_drying', 'drying_time', 'auto_detergent', 'empty_mode',
                'auto_wash', 'wash_level', 'wash_frequency', 'wash_threshold'},
    'carpet': {'strategy', 'boost'},
    'floor': {'collision'},
    'more': {'dnd_enabled', 'dnd_start', 'dnd_end', 'resume', 'child_lock'},
}


def filter_values(model, category, values):
    if model != L10S_ULTRA:
        return values
    return {key: value for key, value in values.items() if key in L10S_OPTIONS[category]}

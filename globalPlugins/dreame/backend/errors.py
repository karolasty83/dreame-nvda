"""Interpret known legacy warnings without discarding their raw values."""
from .model_support import COMMON_SETTINGS_MODELS

SELF_WASH_ERROR_MODELS = COMMON_SETTINGS_MODELS | {'dreame.vacuum.r2228o'}


def effective_error(code, model):
    # Upstream ignores REMOVE_MOP for devices with a self-wash base. Limit
    # this exception to the models whose self-wash hardware we have confirmed.
    if type(code) is int and code == 68 and model in SELF_WASH_ERROR_MODELS:
        return 0
    return code


def normalize_errors(values, model):
    if 'error' in values:
        values['raw_error'] = values['error']
        values['error'] = effective_error(values['raw_error'], model)
    return values

"""DPAPI-protected refresh credentials; no access tokens or plaintext diagnostics."""
import json
from datetime import datetime, timezone
import os
import tempfile

from . import credentials
from .settings import SettingsStore


def write_diagnostic(directory, attempts, success, token_info=None):
    """Store only fixed labels; never responses, account names or credentials."""
    if attempts == ['refresh'] and success:
        code, message = 'refresh_accepted', 'Token odświeżania przyjęty — połączono bez hasła.'
    elif attempts[0] == 'refresh' and 'password' in attempts:
        code, message = ('password_fallback', 'Token odrzucony — połączono hasłem.') if success else (
            'password_fallback_failed', 'Token odrzucony; logowanie hasłem również nie powiodło się.')
    elif attempts[0] == 'password':
        code, message = ('password_login', 'Brak dostępnego tokena — połączono hasłem.') if success else (
            'password_failed', 'Brak dostępnego tokena; logowanie hasłem nie powiodło się.')
    else:
        code, message = 'refresh_failed', 'Nie udało się połączyć tokenem. Nie potwierdzono jego odrzucenia przez serwer.'
    result = dict(version=1, time=datetime.now(timezone.utc).isoformat(), result=code, message=message)
    if token_info:
        result.update(token_info)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory,
                                         prefix='dreame_login.', suffix='.tmp', delete=False) as out:
            temporary = out.name
            json.dump(result, out, ensure_ascii=False, indent=2)
            out.write('\n')
        os.replace(temporary, os.path.join(directory, 'dreame_login_diagnostic.json'))
    except OSError:
        result['diagnostic_saved'] = False
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    return result


def attach(cloud, directory, username, password, region):
    store = SettingsStore(directory)

    def current():
        values = store.load()
        if (values['username'] != username or values['region'] != region
                or credentials.decrypt(values['password']) != password):
            return None
        return values

    values = current()
    cached = None
    if values and values.get('auth_cache'):
        try:
            record = json.loads(credentials.decrypt(values['auth_cache']))
            if (isinstance(record, dict) and record.get('username') == username and record.get('region') == region
                    and isinstance(record.get('refresh_token'), str) and record['refresh_token']):
                cached = record
        except (ValueError, OSError, TypeError, UnicodeError):
            pass  # An unreadable cache falls back to the saved password.
    if cached:
        cloud._secondary_key = cached['refresh_token']
        # Preserve the protocol's client metadata as well as refresh credentials.
        for name in ('_ti', '_region', '_lang', '_ccode', '_vs'):
            if isinstance(cached.get(name), str):
                setattr(cloud, name, cached[name])

    login = cloud.login
    depth = 0
    attempts = []
    observed = cached
    if observed and not isinstance(observed.get('token_observed_since'), str):
        observed['token_observed_since'] = datetime.now(timezone.utc).isoformat()
    token_info = {}
    def persistent_login():
        nonlocal depth, observed, token_info
        before = cloud.auth_key
        if depth == 0:
            attempts.clear()
            token_info = {'token_comparison': 'unknown'}
        attempts.append('refresh' if cloud.auth_key else 'password')
        depth += 1
        result = False
        try:
            result = login()
            if depth == 1 and result and cloud.auth_key:
                now = datetime.now(timezone.utc).isoformat()
                same = before == cloud.auth_key if before else False
                since = (observed.get('token_observed_since') if same and observed
                         and observed.get('refresh_token') == cloud.auth_key else None) or now
                token_info = dict(token_comparison=('same' if same else 'changed') if before else 'first',
                                  token_observed_since=since)
                if attempts == ['refresh']:
                    token_info['refresh_accepted_at'] = now
                values = current()
                if values is not None:
                    record = dict(username=username, region=region, refresh_token=cloud.auth_key)
                    record['token_observed_since'] = since
                    for name in ('_ti', '_region', '_lang', '_ccode', '_vs'):
                        value = getattr(cloud, name, None)
                        if isinstance(value, str):
                            record[name] = value
                    values['auth_cache'] = credentials.encrypt(json.dumps(record))
                    store.save(values)
                    observed = record
            return result
        finally:
            depth -= 1
            if depth == 0:
                cloud.auth_diagnostics = write_diagnostic(directory, attempts, bool(result), token_info)

    # The protocol calls self.login() on expiry and on rejected refresh credentials;
    # wrapping the instance also captures rotated refresh tokens during later reads.
    cloud.login = persistent_login

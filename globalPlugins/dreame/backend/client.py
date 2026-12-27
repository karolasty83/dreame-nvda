"""Shared device operations extracted from dreame_cli.py; no console UI."""

from .vendor.dreame.protocol import DreameVacuumDreameHomeCloudProtocol

def fetch_devices(cloud):
    if not cloud.login():
        raise RuntimeError("Logowanie nie powiodło się. Sprawdź konto, hasło i region Dreame Home.")
    response = cloud.get_devices()
    if not isinstance(response, dict):
        raise RuntimeError("Nie udało się pobrać listy urządzeń z chmury.")
    page = response.get("page")
    records = page.get("records") if isinstance(page, dict) else None
    if not isinstance(records, list):
        raise RuntimeError("Chmura zwróciła nieznany format listy urządzeń.")
    return records

def device_name(device):
    return (device.get("customName")
            or (device.get("deviceInfo") or {}).get("displayName")
            or "Urządzenie bez nazwy")

ACTIONS = {"2": ("Rozpocznij lub wznów sprzątanie", 2, 1),
           "3": ("Wstrzymaj sprzątanie", 2, 2),
           "4": ("Wróć do stacji", 3, 1),
           "5": ("Opróżnij pojemnik robota do worka w stacji", 15, 1),
           "6": ("Zlokalizuj robota", 7, 1)}

STATES = {1: "Odkurzanie", 2: "Bezczynny", 3: "Wstrzymany", 4: "Błąd",
          5: "Powrót do stacji", 6: "Ładowanie", 7: "Mopowanie", 8: "Suszenie mopów",
          9: "Mycie mopów", 10: "Powrót do mycia mopów", 11: "Tworzenie mapy",
          12: "Odkurzanie i mopowanie", 13: "Ładowanie zakończone", 14: "Aktualizacja",
          21: "Mycie wstrzymane", 22: "Opróżnianie pojemnika", 29: "Oczekiwanie na zadanie"}

def read_status(cloud, error_filter=None, diagnostics=None, drying_reporter=None):
    properties = [(2, 1), (3, 1), (2, 2)]
    if drying_reporter is not None:
        properties += [(4, 25), (4, 40), (4, 64), (28, 27), (4, 50)]
    response = cloud.send("get_properties", [
        {"did": str(cloud.device_id), "siid": siid, "piid": piid}
        for siid, piid in properties
    ], retry_count=0)
    if not isinstance(response, list):
        raise RuntimeError("Nie udało się odczytać stanu robota.")
    values = {(item.get("siid"), item.get("piid")): item.get("value")
              for item in response if isinstance(item, dict) and item.get("code") == 0}
    state = values.get((2, 1))
    battery = values.get((3, 1))
    error = values.get((2, 2))
    if diagnostics is not None:
        diagnostics['raw_error'] = error
    if error_filter is not None:
        error = error_filter(error)
    lines = [
        "Stan: " + STATES.get(state, f"Nieznany (kod {state})" if state is not None else "Brak danych"),
        f"Bateria: {battery} procent" if battery is not None else "Bateria: Brak danych",
        "Brak błędów" if type(error) is int and error == 0 else
        f"Kod błędu: {error}" if error is not None else "Kod błędu: Brak danych",
    ]
    legacy_base_drying = (getattr(cloud, '_model', None) == 'dreame.vacuum.r2228o'
                         and state in (6, 13) and values.get((4, 25)) == 2)
    if drying_reporter is not None and (state == 8 or legacy_base_drying):
        drying_lines = [drying_reporter(values)]
        if state != 8:
            drying_lines.insert(0, 'Czynność stacji: Suszenie mopów')
        lines[1:1] = drying_lines
    return lines

def send_action(cloud, command):
    _, siid, aiid = ACTIONS[command]
    response = cloud.send("action", {"did": str(cloud.device_id), "siid": siid,
                                     "aiid": aiid, "in": []}, retry_count=0)
    if not isinstance(response, dict) or response.get("code") != 0:
        code = response.get("code") if isinstance(response, dict) else None
        raise RuntimeError(f"Brak potwierdzenia wykonania polecenia (kod: {code}). "
                           "Odczytaj stan robota przed ponownym wysłaniem.")

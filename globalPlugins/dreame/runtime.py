"""Dreame session in NVDA's Python. Call start/call only on a worker thread."""
import logging
import importlib
from pathlib import Path
import struct
import sys
import threading


class ConnectionError(RuntimeError):
    pass


def activate_libraries():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13) or struct.calcsize("P") != 8:
        raise ConnectionError("Ta paczka wymaga NVDA 2026.3 z Pythonem 3.13 w wersji 64-bitowej.")
    directory = str(Path(__file__).parent / "lib")
    if not Path(directory, "BUNDLED.json").is_file():
        raise ConnectionError("Brak bibliotek w dodatku. Zainstaluj ponownie pełną paczkę Dreame.")
    # Prefer NVDA's already available packages. Never replace modules in sys.modules.
    if directory not in sys.path:
        sys.path.append(directory)
    # NVDA's frozen ciphers package omits aead.py. Add a fallback search path
    # without replacing NVDA's existing modules or native cryptography backend.
    ciphers = importlib.import_module("cryptography.hazmat.primitives.ciphers")
    fallback = str(Path(directory) / "cryptography/hazmat/primitives/ciphers")
    if fallback not in ciphers.__path__:
        ciphers.__path__ = [*ciphers.__path__, fallback]
    logging.getLogger(__package__ + ".backend.vendor.dreame.protocol").disabled = True


class Connection:
    def __init__(self):
        self.stopped = threading.Event()
        self._lock = threading.Lock()
        self._session = None
        self._cleanup_started = False

    def start(self):
        with self._lock:
            if self.stopped.is_set():
                raise ConnectionError("Połączenie anulowane.")
            try:
                activate_libraries()
                from .backend.session import Session
                # Load the native libraries now, so an import error is handled here.
                from .backend import client
            except ConnectionError:
                raise
            except Exception as error:
                # Imports happen before login, so this traceback contains no account data.
                logging.getLogger(__name__).exception("Dreame: błąd ładowania bibliotek")
                detail = ("Brak modułu: " + str(error.name)) if isinstance(error, ModuleNotFoundError) else (
                    type(error).__name__ + ": " + str(error))
                raise ConnectionError("Nie udało się załadować bibliotek Dreame. "
                                      + detail + ". Szczegóły są w dzienniku NVDA.") from None
            self._session = Session()

    def call(self, request):
        with self._lock:
            if self.stopped.is_set() or self._session is None:
                raise ConnectionError("Brak połączenia. Użyj Ponów połączenie lub otwórz panel ponownie.")
            try:
                result = self._session.dispatch(request)
            except RuntimeError as error:
                raise ConnectionError(str(error)) from None
            except Exception:
                # Raw exceptions or server responses may contain credentials.
                raise ConnectionError("Błąd komunikacji z Dreame Home. Sprawdź połączenie i region. "
                                      "Polecenia nie powtórzono.") from None
            if self.stopped.is_set():
                raise ConnectionError("Połączenie anulowane.")
            return result

    def stop(self):
        self.stopped.set()
        if not self._cleanup_started:
            self._cleanup_started = True
            # Closing a session may wait for an active request; never block NVDA's UI.
            threading.Thread(target=self._close, daemon=True, name="Dreame cleanup").start()

    def _close(self):
        with self._lock:
            if self._session is not None:
                try:
                    self._session.close()
                except Exception:
                    pass
                self._session = None

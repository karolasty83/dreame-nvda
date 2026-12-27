"""Password encryption with per-user Windows DPAPI; no third-party modules."""
import base64
import ctypes
from ctypes import wintypes


class DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _transform(data, protect):
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = DataBlob()
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    function.argtypes = [ctypes.POINTER(DataBlob),
                         wintypes.LPCWSTR if protect else ctypes.POINTER(wintypes.LPWSTR),
                         ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                         wintypes.DWORD, ctypes.POINTER(DataBlob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(source), "NVDA Dreame" if protect else None,
                    None, None, None, 1, ctypes.byref(result)):
        raise OSError("Nie udało się odczytać lub zabezpieczyć hasła przez Windows.")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel.LocalFree(result.pbData)


def encrypt(password):
    return base64.b64encode(_transform(password.encode("utf-8"), True)).decode("ascii") if password else ""


def decrypt(value):
    return _transform(base64.b64decode(value, validate=True), False).decode("utf-8") if value else ""

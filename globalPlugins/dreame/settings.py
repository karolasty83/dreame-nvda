"""Persistent settings beside add-on directories, independent of add-on updates."""
import json
import os
from pathlib import Path
import tempfile

FILENAME = "dreame_config.json"
REGIONS = {"eu", "cn", "us", "ru", "sg", "kr"}


class SettingsError(RuntimeError):
    pass


def defaults():
    return {"username": "", "password": "", "region": "eu"}


def validate(data):
    if not isinstance(data, dict):
        raise SettingsError("Nieprawidłowy format dreame_config.json.")
    if data.get("version", 1) != 1:
        raise SettingsError("Nieobsługiwana wersja dreame_config.json.")
    result = defaults()
    for key in result:
        value = data.get(key, result[key])
        if not isinstance(value, str):
            raise SettingsError("Nieprawidłowy format dreame_config.json.")
        result[key] = value
    if result["region"] not in REGIONS:
        raise SettingsError("Nieprawidłowy region w dreame_config.json.")
    if isinstance(data.get("auth_cache"), str):
        result["auth_cache"] = data["auth_cache"]
    return result


class SettingsStore:
    def __init__(self, addons_directory):
        self.path = Path(addons_directory) / FILENAME

    def load(self):
        try:
            text = self.path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return defaults()
        except (OSError, UnicodeError):
            raise SettingsError("Nie można odczytać pliku " + str(self.path)) from None
        try:
            return validate(json.loads(text))
        except (ValueError, UnicodeError):
            raise SettingsError("Nieprawidłowa zawartość pliku " + str(self.path)) from None

    def save(self, data):
        values = validate(data)
        # Preserve cached authentication only while the saved account is unchanged.
        previous = self.load()
        same_account = all(values.get(k) == previous.get(k) for k in defaults())
        if (not same_account and previous.get("auth_cache") and values["password"]
                and values["username"] == previous["username"]
                and values["region"] == previous["region"]):
            # DPAPI produces different ciphertext when the same password is saved again.
            from .credentials import decrypt
            try:
                same_account = decrypt(values["password"]) == decrypt(previous["password"])
            except (OSError, ValueError, UnicodeError):
                pass
        if same_account and "auth_cache" not in values and previous.get("auth_cache"):
            values["auth_cache"] = previous["auth_cache"]
        if not same_account:
            values.pop("auth_cache", None)
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix="dreame_config.", suffix=".tmp", delete=False) as file:
                temporary = Path(file.name)
                json.dump({"version": 1, **values}, file, ensure_ascii=False, indent=2)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        except OSError:
            raise SettingsError("Nie można zapisać pliku " + str(self.path)
                                + ". Poprzednie ustawienia pozostały bez zmian.") from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def migrate(self, legacy):
        """Copy only the old account fields, and never overwrite an existing JSON file."""
        if self.path.exists():
            return self.load()
        values = validate({key: legacy.get(key, default) for key, default in defaults().items()})
        if values != defaults():
            self.save(values)
        return values

"""Persistent Dreame session; all methods run on the network worker."""

class Session:
    def __init__(self):
        self.cloud = None
        self.devices = []
        self.selected = None

    def close(self):
        cloud, self.cloud = self.cloud, None
        self.devices = []
        self.selected = None
        if cloud:
            cloud.disconnect()

    def select(self, device_id):
        if not self.cloud:
            raise RuntimeError("Najpierw połącz się z Dreame Home.")
        device = next((d for d in self.devices if str(d.get("did")) == str(device_id)), None)
        if device is None:
            raise RuntimeError("Nie znaleziono wybranego robota.")
        self.selected = None
        self.cloud._did = str(device["did"])
        if not self.cloud.get_device_info():
            raise RuntimeError("Nie udało się pobrać danych połączenia z robotem.")
        self.selected = str(device["did"])
        return {"selected": self.selected, "message": "Wybrano robota."}

    def dispatch(self, request):
        from .client import fetch_devices, device_name, read_status, send_action
        from .vendor.dreame.protocol import DreameVacuumDreameHomeCloudProtocol
        method = request.get("method")
        if method == "connect":
            self.close()
            self.cloud = DreameVacuumDreameHomeCloudProtocol(
                request["username"], request["password"], country=request["region"])
            if request.get("config_directory"):
                from ..auth_cache import attach
                attach(self.cloud, request["config_directory"], request["username"],
                       request["password"], request["region"])
            try:
                self.devices = [d for d in fetch_devices(self.cloud)
                                if ".vacuum." in d.get("model", "") and d.get("did")]
                if not self.devices:
                    raise RuntimeError("Logowanie udane, ale w tym regionie nie znaleziono robotów.")
                if len(self.devices) == 1:
                    self.select(self.devices[0]["did"])
                return {"devices": [{"id": str(d["did"]), "name": device_name(d),
                                     "model": d.get("model", ""),
                                     "online": d.get("online") if type(d.get("online")) is bool else None}
                                    for d in self.devices],
                        "selected": self.selected, "message": "Połączono z Dreame Home."}
            except Exception:
                self.close()
                raise
        if method == "select":
            return self.select(request.get("device"))
        if method == "disconnect":
            self.close()
            return {"message": "Rozłączono."}
        if not self.cloud or not self.selected:
            raise RuntimeError("Najpierw połącz się i wybierz robota.")
        if method == "status":
            from .errors import effective_error
            from .drying import remaining_report
            model = next((d.get('model') for d in self.devices
                          if str(d.get('did')) == self.selected), None)
            diagnostics = {}
            lines = read_status(self.cloud, error_filter=lambda code: effective_error(code, model),
                                diagnostics=diagnostics,
                                drying_reporter=lambda values: remaining_report(values, model))
            return {"message": ". ".join(lines), "diagnostics": diagnostics}
        if method == "dock_status":
            from .dock import read_status as read_dock_status
            return {"dock": read_dock_status(self.cloud), "message": "Odczytano stan stacji dokującej."}
        if method == "history":
            from .history import read
            return {"history": read(self.cloud), "message": "Odczytano historię sprzątania."}
        if method == "statistics":
            from .statistics import read
            return {"statistics": read(self.cloud), "message": "Odczytano statystyki sprzątania."}
        if method in ("room_floor", "save_room_floor"):
            from . import room_floor
            if method == "room_floor":
                data = room_floor.read(self.cloud, request.get("identifier"), request.get("map_id"))
                return {"room_floor": data, "message": "Odczytano właściwości podłogi pomieszczenia."}
            return room_floor.apply(self.cloud, request.get("identifier"), request.get("material"),
                                    request.get("direction"), request.get("original"))
        if method in ("maps", "rename_room"):
            from . import maps
            if method == "maps":
                return {"maps": maps.read(self.cloud), "message": "Odczytano pomieszczenia aktywnej mapy."}
            return maps.rename(self.cloud, request.get("identifier"), request.get("name"), request.get("original"))
        if method == "dock_action":
            from .dock import perform
            return perform(self.cloud, request.get("operation"))
        if method == "station_maintenance":
            from .station_maintenance import perform
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            return perform(self.cloud, model, request.get("operation"))
        if method == "more_action":
            from .more_settings import perform
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            return perform(self.cloud, model, request.get("operation"), request.get("confirmed", False))
        if method in ("accessories", "reset_accessory"):
            from . import accessories
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            if method == "accessories":
                return {"accessories": accessories.read(self.cloud, model), "message": "Odczytano użycie akcesoriów."}
            return accessories.reset(self.cloud, model, request.get("item"), request.get("confirmed"), request.get("original"))
        if method in ("robot_settings", "save_robot_settings", "carpet_settings", "save_carpet_settings"):
            from . import robot_settings, carpet_settings
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            if method == "robot_settings":
                return robot_settings.read(self.cloud, model)
            if method == "carpet_settings":
                return {"carpet_settings": carpet_settings.read(self.cloud, model),
                        "message": "Odczytano ustawienia dywanów."}
            module = robot_settings if method == "save_robot_settings" else carpet_settings
            return module.apply(self.cloud, model, request.get("changes"), request.get("original"))
        if method in ("station_settings", "save_station_settings"):
            from .station_settings import read, apply
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            if method == "station_settings":
                return {"station_settings": read(self.cloud, model), "message": "Odczytano ustawienia stacji."}
            return apply(self.cloud, model, request.get("changes"), request.get("original"))
        if method in ("schedules", "schedule_options", "create_schedule", "delete_schedule", "set_schedule_enabled", "schedule_edit_options", "update_schedule"):
            from . import schedules
            model = next((d.get("model") for d in self.devices
                          if str(d.get("did")) == self.selected), None)
            if method == "schedules":
                return {"schedules": schedules.read(self.cloud, model), "message": "Odczytano harmonogram z robota."}
            if method == "schedule_options":
                return {"schedule_options": schedules.options(self.cloud, model), "message": "Otwieranie formularza zadania."}
            if method == "schedule_edit_options":
                return {"schedule_options": schedules.edit_options(self.cloud, model, request.get("identifier"), request.get("original")),
                        "message": "Odczytano ustawienia zadania do edycji."}
            if method == "update_schedule":
                return schedules.update_task(self.cloud, model, request.get("identifier"), request.get("plan"), request.get("original"))
            if method == "create_schedule":
                return schedules.create(self.cloud, model, request.get("plan"), request.get("original"))
            if method == "set_schedule_enabled":
                return schedules.set_enabled(self.cloud, model, request.get("identifier"), request.get("enabled"), request.get("original"))
            return schedules.delete(self.cloud, model, request.get("identifier"), request.get("original"), request.get("confirmed"))
        if method == "cleaning_options":
            from .cleaning import options
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            return {"options": options(self.cloud, model), "message": "Odczytano ustawienia. Otwieranie kreatora sprzątania."}
        if method == "start_cleaning":
            from .cleaning import start
            model = next((device.get("model") for device in self.devices
                          if str(device.get("did")) == self.selected), None)
            return start(self.cloud, request.get("plan"), model)
        if method == "action" and request.get("command") in {"2", "3", "4", "5", "6"}:
            send_action(self.cloud, request["command"])
            return {"message": "Robot potwierdził polecenie lokalizacji dźwiękiem." if request["command"] == "6"
                    else "Robot potwierdził przyjęcie polecenia."}
        raise RuntimeError("Nieznane polecenie.")


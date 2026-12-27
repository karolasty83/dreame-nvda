"""Keyboard-accessible cleaning wizard; no network writes until Start is pressed."""
import wx
from wx.lib.scrolledpanel import ScrolledPanel
from gui import guiHelper
import ui

from .backend.cleaning import describe, MODE_NAMES, ROUTE_NAMES, route_choices, SUCTION_NAMES
from .backend.room_routes import room_route
from .backend.moisture import room_level
from .moisture_control import MoistureControl


class CleaningWizard(wx.Dialog):
    def __init__(self, parent, options):
        super().__init__(parent, title="Kreator sprzątania Dreame", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.step = 0
        self.mapId = options.get("map_id")
        self.rooms = options.get("rooms", [])
        self.roomById = {room["id"]: room for room in self.rooms}
        self.roomOrder = []
        self.routeSupported = options.get("route_supported", False)
        self.currentRoute = options.get("cleaning_route")
        self.routeCodes = []
        self.suctionSupported = options.get("suction_supported", False)
        self.legacyL10s = options.get('legacy_l10s', False)
        self.routeNames = {1:'Standardowy',2:'Zagęszczony'} if self.legacyL10s else ROUTE_NAMES
        self.maxSuctionSupported = options.get('max_suction_supported', self.suctionSupported)
        rawSettings = options.get("room_settings", {})
        self.roomSettings = {room["id"]: {"id": room["id"], "name": room["name"],
            "mode": rawSettings[str(room["id"])][4], "suction": rawSettings[str(room["id"])][0],
            "cycles": rawSettings[str(room["id"])][2], "route_supported": self.routeSupported, "original": rawSettings[str(room["id"])].copy()}
            for room in self.rooms if str(room["id"]) in rawSettings}
        self.individualSupported = bool(self.rooms) and len(self.roomSettings) == len(self.rooms)
        self.allRoomOrder = [value for value in options.get("sequence", []) if value in self.roomById]
        self.allRoomOrder += [room["id"] for room in self.rooms if room["id"] not in self.allRoomOrder]
        outer = wx.BoxSizer(wx.VERTICAL)
        self.heading = wx.StaticText(self, label="Krok 1 z 3. Jak chcesz sprzątać?")
        outer.Add(self.heading, flag=wx.ALL, border=10)
        self.book = wx.Simplebook(self)
        outer.Add(self.book, proportion=1, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=10)
        self.profileCodes = ["genius", "custom"] if options["genius_supported"] else ["custom"]
        first, helper = self.page(self.book)
        self.profile = helper.addLabeledControl("&Sposób sprzątania:", wx.Choice,
            choices=["CleanGenius — robot dobiera parametry" if code == "genius" else "Własne ustawienia"
                     for code in self.profileCodes])
        current = "genius" if options.get("genius") in (1, 2) and options["genius_supported"] else "custom"
        self.profile.SetSelection(self.profileCodes.index(current))
        if not options["genius_supported"]:
            helper.addItem(wx.StaticText(first, label="Robot nie udostępnił pełnych ustawień CleanGenius."))
        helper.addItem(wx.StaticText(first, label="Możesz wybrać cały dom albo pomieszczenia."))

        second, secondHelper = self.page(self.book)
        self.details = wx.Simplebook(second)
        secondHelper.addItem(self.details, proportion=1, flag=wx.EXPAND)
        genius, geniusHelper = self.page(self.details)
        self.intensity = geniusHelper.addLabeledControl("&Dokładność CleanGenius:", wx.Choice,
                                                       choices=["Sprzątanie rutynowe", "Sprzątanie dokładne"])
        self.intensity.SetSelection(1 if options.get("genius") == 2 else 0)
        self.geniusMode = geniusHelper.addLabeledControl("&Rodzaj sprzątania:", wx.Choice,
            choices=[MODE_NAMES[2], MODE_NAMES[3]])
        self.geniusMode.SetSelection(1 if options.get("genius_mode") == 3 else 0)
        geniusHelper.addItem(wx.StaticText(genius, label="Siłę ssania i ilość wody dobierze robot."))
        custom, customHelper = self.page(self.details)
        self.parameters = customHelper.addLabeledControl("&Parametry pomieszczeń:", wx.Choice,
            choices=["Wspólne ustawienia", "Osobne dla pomieszczeń"])
        self.parameters.SetSelection(0)
        self.parameters.Enable(self.individualSupported)
        self.parameters.Bind(wx.EVT_CHOICE, self.onParameters)
        customHelper.addItem(wx.StaticText(custom, label=(
            "Osobne ustawienia zmienisz w kroku wyboru obszarów, przyciskiem Ustawienia pomieszczenia."
            if self.individualSupported else options.get("room_settings_error") or "Nie odczytano osobnych ustawień pomieszczeń.")))
        self.customMode = customHelper.addLabeledControl("&Co chcesz zrobić?", wx.Choice,
                                                        choices=[MODE_NAMES[mode] for mode in options.get('mode_codes',range(4))])
        self.customMode.SetSelection(options.get("mode", 2))
        self.suction = customHelper.addLabeledControl("&Siła ssania:", wx.Choice,
                                                      choices=list(SUCTION_NAMES.values()))
        self.suction.SetSelection(options["suction"] if self.suctionSupported else wx.NOT_FOUND)
        self.maxSuction = customHelper.addItem(wx.CheckBox(custom, label="&Maksymalne ssanie"))
        self.maxSuction.SetValue(self.maxSuctionSupported and options.get("max_suction") == 1)
        self.maxSuction.Show(self.maxSuctionSupported)
        self.suctionInfo = customHelper.addItem(wx.StaticText(custom, label=(
            "Odczytana siła ssania: " + SUCTION_NAMES[options["suction"]] + ". Maksymalne ssanie: "
            + ("Włączone." if options.get("max_suction") == 1 else "Wyłączone.")
            if self.suctionSupported else "Wybór ssania niedostępny: brak obsługi lub poprawnego odczytu.")))
        self.maxSuction.Bind(wx.EVT_CHECKBOX, self.updateSuction)
        self.updateSuction()
        maxNote = customHelper.addItem(wx.StaticText(custom, label=
            "Maksymalne ssanie: tylko odkurzanie lub najpierw odkurzanie, potem mopowanie.\n"
            "Gdy jest włączone, zwykły poziom ssania jest nieaktywny."))
        maxNote.Show(self.maxSuctionSupported)
        if self.legacyL10s:
            self.suctionInfo.SetLabel('L10s Ultra: cztery poziomy ssania od Cichego do Turbo.')
        self.customRoute = customHelper.addLabeledControl("&Rodzaj przejazdu:", wx.Choice, choices=[])
        currentRouteName = self.routeNames.get(self.currentRoute, "Nie odczytano")
        self.routeInfo = customHelper.addItem(wx.StaticText(custom,
            label="Odczytany rodzaj przejazdu: " + currentRouteName + "." if self.routeSupported
            else "Wybór przejazdu niedostępny: brak obsługi lub poprawnego odczytu dla tego modelu."))
        self.customMode.Bind(wx.EVT_CHOICE, self.onMode)
        self.updateRoutes(self.currentRoute, announce=False)
        self.cycles = customHelper.addLabeledControl("&Liczba cykli:", wx.Choice,
                                                     choices=["1", "2", "3"])
        self.cycles.SetSelection(0)
        self.cycles.Enable(bool(self.rooms) and type(self.mapId) is int)
        customHelper.addItem(wx.StaticText(custom, label=(
            "Liczba cykli dotyczy każdego pomieszczenia objętego tym sprzątaniem. Domyślnie: 1."
            if self.cycles.IsEnabled() else "Wybór liczby cykli wymaga odczytu pomieszczeń aktywnej mapy.")))
        self.moisture = None if self.legacyL10s else MoistureControl(custom, customHelper, options.get("wetness"))
        self.waterLevel = None
        if self.legacyL10s:
            self.waterLevel = customHelper.addLabeledControl('&Nawilżenie mopów:', wx.Choice,
                                                             choices=['Niskie','Średnie','Wysokie'])
            water = options.get('water_level')
            self.waterLevel.SetSelection(water-1 if water in (1,2,3) else wx.NOT_FOUND)
            self.waterAvailable = water in (1,2,3)

        areas, areaHelper = self.page(self.book)
        self.scopeCodes = ["rooms", "all"] if self.rooms else ["all"]
        self.scope = areaHelper.addLabeledControl("&Jakie obszary posprzątać?", wx.Choice,
            choices=["Wybrane pomieszczenia" if code == "rooms" else "Cały dom" for code in self.scopeCodes])
        self.scope.SetSelection(self.scopeCodes.index('all') if current == 'genius' else 0)
        self.scope.Bind(wx.EVT_CHOICE, self.onScope)
        if not self.rooms:
            areaHelper.addItem(wx.StaticText(areas, label=options.get("rooms_error") or "Nie odczytano listy pomieszczeń."))
        areaHelper.addItem(wx.StaticText(areas, label="Tab przechodzi między pomieszczeniami, Spacja zaznacza. Kolejność zaznaczania ustala trasę."))
        self.roomPanel = ScrolledPanel(areas, size=(550, 180))
        roomSizer = wx.BoxSizer(wx.VERTICAL)
        self.checkboxes = {}
        for room in self.rooms:
            checkbox = wx.CheckBox(self.roomPanel, label=room["name"])
            self.checkboxes[room["id"]] = checkbox
            checkbox.Bind(wx.EVT_CHECKBOX, lambda event, identifier=room["id"]: self.toggleRoom(identifier, event.IsChecked()))
            roomSizer.Add(checkbox, flag=wx.ALL, border=3)
        self.roomPanel.SetSizer(roomSizer)
        self.roomPanel.SetupScrolling(scroll_x=False)
        areaHelper.addItem(self.roomPanel, flag=wx.EXPAND)
        self.orderList = areaHelper.addLabeledControl("Kolejność sprzątania:", wx.ListBox, choices=[], size=(550, 90))
        self.orderList.Bind(wx.EVT_LISTBOX, self.updateMoveButtons)
        self.orderList.Bind(wx.EVT_KEY_DOWN, self.onOrderKey)
        moveSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.moveUp = wx.Button(areas, label="Przesuń wcześniej")
        self.moveDown = wx.Button(areas, label="Przesuń później")
        self.moveUp.Bind(wx.EVT_BUTTON, lambda event: self.moveRoom(-1))
        self.moveDown.Bind(wx.EVT_BUTTON, lambda event: self.moveRoom(1))
        moveSizer.Add(self.moveUp, flag=wx.ALL, border=3)
        moveSizer.Add(self.moveDown, flag=wx.ALL, border=3)
        areaHelper.addItem(moveSizer)
        self.settingsList = areaHelper.addLabeledControl("Ustawienia poszczególnych pomieszczeń:", wx.ListBox,
                                                        choices=[], size=(550, 100))
        self.settingsButton = areaHelper.addItem(wx.Button(areas, label="&Ustawienia pomieszczenia…"))
        self.settingsButton.Bind(wx.EVT_BUTTON, self.onRoomSettings)
        self.onScope()

        final, finalHelper = self.page(self.book)
        self.summary = finalHelper.addLabeledControl("&Podsumowanie:", wx.TextCtrl,
                                                     style=wx.TE_READONLY | wx.TE_MULTILINE, size=(550, 200))
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.back = wx.Button(self, label="&Wstecz")
        self.next = wx.Button(self, label="&Dalej")
        self.cancel = wx.Button(self, wx.ID_CANCEL, label="&Anuluj")
        for button in (self.back, self.next, self.cancel):
            buttons.Add(button, flag=wx.ALL, border=5)
        outer.Add(buttons, flag=wx.ALIGN_RIGHT | wx.ALL, border=5)
        self.back.Bind(wx.EVT_BUTTON, self.onBack)
        self.next.Bind(wx.EVT_BUTTON, self.onNext)
        self.SetSizerAndFit(outer)
        self.SetMinSize(self.GetSize())
        self.onParameters()
        self.updateStep(announce=False)

    def page(self, book):
        panel = wx.Panel(book)
        sizer = wx.BoxSizer(wx.VERTICAL)
        panel.SetSizer(sizer)
        book.AddPage(panel, "")
        return panel, guiHelper.BoxSizerHelper(panel, sizer=sizer)

    def plan(self):
        profile = self.profileCodes[self.profile.GetSelection()]
        if profile == "genius":
            result = {"profile": profile, "mode": (2, 3)[self.geniusMode.GetSelection()],
                      "intensity": self.intensity.GetSelection() + 1}
            if self.scopeCodes[self.scope.GetSelection()] == 'rooms':
                result.update(scope='rooms', map_id=self.mapId, rooms=self.roomOrder.copy(),
                              room_names=[self.roomById[value]['name'] for value in self.roomOrder])
            return result
        result = {"profile": profile, "mode": self.customMode.GetSelection(),
                  "scope": self.scopeCodes[self.scope.GetSelection()]}
        if self.parameters.GetSelection() == 1:
            identifiers = self.roomOrder if result["scope"] == "rooms" else self.allRoomOrder
            result.update({"map_id": self.mapId,
                           "individual": [dict(self.roomSettings[value]) for value in identifiers]})
            result["rooms" if result["scope"] == "rooms" else "all_rooms"] = identifiers.copy()
            return result
        if self.suctionSupported and result["mode"] != 1:
            result["suction"] = self.suction.GetSelection()
            if self.maxSuctionSupported:
                result["max_suction"] = int(self.maxSuction.GetValue()) if result["mode"] in (0, 3) else 0
        if self.waterLevel is not None and self.waterLevel.IsEnabled():
            result['water_level'] = self.waterLevel.GetSelection()+1
        if self.moisture is not None and self.moisture.available and result["mode"] != 0:
            result["wetness"] = self.moisture.value()
        if self.routeSupported:
            if self.legacyL10s:
                if result['mode'] != 0:
                    result['tight_mopping'] = int(self.routeCodes[self.customRoute.GetSelection()]==2)
            else:
                result["cleaning_route"] = self.routeCodes[self.customRoute.GetSelection()]
        if self.cycles.IsEnabled():
            result["cycles"] = self.cycles.GetSelection() + 1
            if result["scope"] == "all":
                result.update({"map_id": self.mapId, "all_rooms": [room["id"] for room in self.rooms]})
        if result["scope"] == "rooms":
            result.update({"map_id": self.mapId, "rooms": self.roomOrder.copy(),
                           "room_names": [self.roomById[identifier]["name"] for identifier in self.roomOrder]})
        return result

    def onParameters(self, event=None):
        individual = self.parameters.GetSelection() == 1
        self.customMode.Enable(not individual)
        self.updateRoutes(self.routeCodes[self.customRoute.GetSelection()] if self.routeCodes else self.currentRoute, announce=False)
        self.updateSuction()
        self.cycles.Enable(not individual and bool(self.rooms) and type(self.mapId) is int)
        if self.moisture is not None:
            self.moisture.enable(not individual and self.customMode.GetSelection() != 0)
        if self.waterLevel is not None:
            self.waterLevel.Enable(self.waterAvailable and not individual and self.customMode.GetSelection()!=0)
        if individual:
            for control in (self.suction, self.maxSuction, self.customRoute):
                control.Disable()
        self.updateRoomSettings()

    def updateRoomSettings(self):
        if not hasattr(self, "settingsList"):
            return
        selected = self.settingsList.GetSelection()
        previous = self.settingsIds[selected] if hasattr(self, "settingsIds") and 0 <= selected < len(self.settingsIds) else None
        individual = (self.profileCodes[self.profile.GetSelection()] == 'custom'
                      and self.parameters.GetSelection() == 1)
        self.settingsIds = (self.roomOrder.copy() if self.scopeCodes[self.scope.GetSelection()] == "rooms"
                            else self.allRoomOrder.copy()) if individual else []
        labels = []
        for identifier in self.settingsIds:
            item = self.roomSettings[identifier]
            suction = "ssanie nieużywane" if item["mode"] == 1 else SUCTION_NAMES[item["suction"]]
            labels.append(f"{item['name']}: {MODE_NAMES[item['mode']]}, {suction}, cykle {item['cycles']}")
            route = item.get("cleaning_route", room_route(item["original"]))
            labels[-1] += ", przejazd " + self.routeNames.get(route, "zapisane ustawienie")
            level = item.get("wetness", room_level(item["original"]))
            if item["mode"] != 0 and level is not None:
                labels[-1] += f", nawilżenie {level} z 32"
        self.settingsList.SetItems(labels)
        if labels:
            self.settingsList.SetSelection(self.settingsIds.index(previous) if previous in self.settingsIds else 0)
        self.settingsList.Enable(individual and bool(labels))
        self.settingsButton.Enable(individual and bool(labels))

    def onRoomSettings(self, event):
        index = self.settingsList.GetSelection()
        if not 0 <= index < len(self.settingsIds):
            return
        from .room_settings_dialog import RoomSettingsDialog
        identifier = self.settingsIds[index]
        with RoomSettingsDialog(self, self.roomSettings[identifier]) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.roomSettings[identifier] = dialog.result()
        self.updateRoomSettings()
        self.settingsList.SetFocus()

    def onMode(self, event):
        index = self.customRoute.GetSelection()
        previous = self.routeCodes[index] if 0 <= index < len(self.routeCodes) else self.currentRoute
        self.updateRoutes(previous)
        self.updateSuction(event)
        if self.moisture is not None:
            self.moisture.enable(self.parameters.GetSelection() == 0 and self.customMode.GetSelection() != 0)
        if self.waterLevel is not None:
            self.waterLevel.Enable(self.waterAvailable and self.parameters.GetSelection()==0 and self.customMode.GetSelection()!=0)

    def updateSuction(self, event=None):
        mode = self.customMode.GetSelection()
        if mode == 2 and self.maxSuction.GetValue():
            self.maxSuction.SetValue(False)
            if event is not None:
                ui.message("Maksymalne ssanie niedostępne przy jednoczesnym odkurzaniu i mopowaniu. Wyłączono tę opcję.")
        self.maxSuction.Enable(self.maxSuctionSupported and mode in (0, 3))
        self.suction.Enable(self.suctionSupported and mode != 1 and not (mode in (0, 3) and self.maxSuction.GetValue()))

    def updateRoutes(self, previous, announce=True):
        if not self.routeSupported:
            self.customRoute.SetItems(["Niedostępny"])
            self.customRoute.SetSelection(0)
            self.customRoute.Disable()
            return
        self.routeCodes = ([1] if self.customMode.GetSelection()==0 else [1,2]) if self.legacyL10s else route_choices(self.customMode.GetSelection())
        selected = previous if previous in self.routeCodes else 1
        self.customRoute.SetItems([self.routeNames[code] for code in self.routeCodes])
        self.customRoute.SetSelection(self.routeCodes.index(selected))
        self.customRoute.Enable(self.parameters.GetSelection() == 0 and (not self.legacyL10s or self.customMode.GetSelection()!=0))
        if previous != selected:
            message = "Poprzedni przejazd niedostępny dla tego rodzaju sprzątania. Wybrano: " + self.routeNames[selected] + "."
            self.routeInfo.SetLabel("Odczytany rodzaj przejazdu: " + self.routeNames.get(self.currentRoute, "Nie odczytano") + ". " + message)
            if announce:
                ui.message(message)
        else:
            self.routeInfo.SetLabel("Odczytany rodzaj przejazdu: " + self.routeNames.get(self.currentRoute, "Nie odczytano") + ".")

    def steps(self):
        return [0, 1, 2, 3]

    def onScope(self, event=None):
        enabled = self.scopeCodes[self.scope.GetSelection()] == "rooms"
        self.roomPanel.Enable(enabled)
        self.orderList.Enable(enabled)
        self.updateMoveButtons()
        self.updateRoomSettings()

    def toggleRoom(self, identifier, checked):
        if checked and identifier not in self.roomOrder:
            self.roomOrder.append(identifier)
        elif not checked and identifier in self.roomOrder:
            self.roomOrder.remove(identifier)
        self.updateOrder(identifier if checked else None)
        name = self.roomById[identifier]["name"]
        ui.message(f"{name}: pozycja {self.roomOrder.index(identifier) + 1}." if checked else f"{name}: usunięto z trasy.")

    def updateOrder(self, selected=None):
        for identifier, checkbox in self.checkboxes.items():
            name = self.roomById[identifier]["name"]
            checkbox.SetLabel(f"{self.roomOrder.index(identifier) + 1}. {name}" if identifier in self.roomOrder else name)
        self.orderList.SetItems([f"{index}. {self.roomById[identifier]['name']}"
                                 for index, identifier in enumerate(self.roomOrder, 1)])
        if selected in self.roomOrder:
            self.orderList.SetSelection(self.roomOrder.index(selected))
        self.updateMoveButtons()
        self.updateRoomSettings()

    def updateMoveButtons(self, event=None):
        index = self.orderList.GetSelection()
        enabled = self.scopeCodes[self.scope.GetSelection()] == "rooms"
        self.moveUp.Enable(enabled and index != wx.NOT_FOUND and index > 0)
        self.moveDown.Enable(enabled and index != wx.NOT_FOUND and index < len(self.roomOrder) - 1)

    def moveRoom(self, direction):
        index = self.orderList.GetSelection()
        target = index + direction
        if index == wx.NOT_FOUND or not 0 <= target < len(self.roomOrder):
            return
        identifier = self.roomOrder[index]
        self.roomOrder[index], self.roomOrder[target] = self.roomOrder[target], self.roomOrder[index]
        self.updateOrder(identifier)
        self.orderList.SetFocus()
        ui.message(f"{self.roomById[identifier]['name']}: pozycja {target + 1}.")

    def onOrderKey(self, event):
        if event.ControlDown() and event.GetKeyCode() in (wx.WXK_UP, wx.WXK_DOWN):
            self.moveRoom(-1 if event.GetKeyCode() == wx.WXK_UP else 1)
        else:
            event.Skip()

    def updateStep(self, announce=True):
        self.book.SetSelection(self.step)
        steps = self.steps()
        self.back.Enable(self.step > 0)
        self.next.SetLabel("&Rozpocznij sprzątanie" if self.step == 3 else "&Dalej")
        titles = ["Jak chcesz sprzątać?", "Wybierz opcje sprzątania", "Wybierz obszary i kolejność", "Sprawdź i rozpocznij"]
        heading = f"Krok {steps.index(self.step) + 1} z {len(steps)}. {titles[self.step]}."
        self.heading.SetLabel(heading)
        self.SetTitle("Kreator sprzątania Dreame — " + heading)
        if self.step == 0:
            focus = self.profile
        elif self.step == 1:
            genius = self.profileCodes[self.profile.GetSelection()] == "genius"
            self.details.SetSelection(0 if genius else 1)
            focus = self.intensity if genius else self.parameters if self.parameters.IsEnabled() else self.customMode
        elif self.step == 2:
            self.updateRoomSettings()
            focus = self.scope
        else:
            self.summary.ChangeValue(describe(self.plan()))
            focus = self.summary
        self.Layout()
        if announce:
            ui.message(heading)
        wx.CallAfter(focus.SetFocus)

    def onBack(self, event):
        if self.step > 0:
            steps = self.steps()
            self.step = steps[steps.index(self.step) - 1]
            self.updateStep()

    def onNext(self, event):
        if self.step == 2 and self.scopeCodes[self.scope.GetSelection()] == "rooms" and not self.roomOrder:
            ui.message("Zaznacz co najmniej jedno pomieszczenie albo wybierz Cały dom.")
            if self.checkboxes:
                next(iter(self.checkboxes.values())).SetFocus()
            return
        if self.step < 3:
            steps = self.steps()
            self.step = steps[steps.index(self.step) + 1]
            self.updateStep()
        else:
            self.EndModal(wx.ID_OK)

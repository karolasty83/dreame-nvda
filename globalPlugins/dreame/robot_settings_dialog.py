"""Keyboard-accessible category list and staged station settings."""
import wx
from gui import guiHelper
from .carpet_settings_panel import CarpetSettingsPanel
from .floor_settings_panel import FloorSettingsPanel
from .extend_settings_panel import ExtendSettingsPanel
from .accessories_panel import AccessoriesPanel
from .settings_book import SettingsBook
from .voice_settings_panel import VoiceSettingsPanel
from .more_settings_panel import MoreSettingsPanel


class RobotSettingsDialog(wx.Dialog):
    def __init__(self, parent, controller, result):
        super().__init__(parent, title="Ustawienia robota",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.controller = controller
        self.closeAfterSave = False
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.categories = helper.addLabeledControl("&Kategorie:", wx.ListBox, choices=[
            "Stacja dokująca", "Ustawienia sprzątania dywanów", "Ustawienia czyszczenia podłogi",
            "Ustawienia MopExtend kierowanego AI", "Język i głośność", "Więcej funkcji", "Użycie akcesoriów"])
        self.categories.SetSelection(0)
        self.pages = helper.addItem(SettingsBook(self))
        self.station = wx.Panel(self.pages)
        stationSizer = wx.BoxSizer(wx.VERTICAL)
        stationHelper = guiHelper.BoxSizerHelper(self.station, sizer=stationSizer)
        self.tabs = stationHelper.addItem(wx.Notebook(self.station), proportion=1, flag=wx.EXPAND)
        self.booleans = {}
        self.choices = {}
        empty, emptyHelper = self.tab("Opróżnianie")
        self.emptyMode = self.choice(empty, emptyHelper, "&Automatyczne opróżnianie:", "empty_mode",
            [(0, "Wyłączone"), (1, "Standardowe"), (2, "Częściej"), (3, "Rzadziej")])
        wash, washHelper = self.tab("Pranie mopów")
        self.autoWash = self.boolean(wash, washHelper, "&Autopranie mopów", "auto_wash")
        self.washFrequency = self.choice(wash, washHelper, "&Powrót do prania:", "wash_frequency",
            [(1, "Według powierzchni"), (2, "Według czasu"), (3, "Po każdym pomieszczeniu")])
        self.thresholdLabel = washHelper.addItem(wx.StaticText(wash, label="Próg powrotu:"))
        self.washThreshold = washHelper.addItem(wx.SpinCtrl(wash, min=0, max=255))
        self.washThreshold.SetName("Próg powrotu")
        self.frequencySelection = None
        self.frequencyCache = {}
        self.washFrequency.Bind(wx.EVT_CHOICE, self.onFrequency)
        self.smartWashing = self.boolean(wash, washHelper, "&Inteligentne pranie", "smart_washing")
        self.washLevel = self.choice(wash, washHelper, "&Tryb prania:", "wash_level",
            [(0, "Lekkie / oszczędne"), (1, "Standardowe"), (2, "Głębokie")])
        self.temperature = self.choice(wash, washHelper, "T&emperatura prania:", "temperature",
            [(0, "Normalna"), (1, "Letnia"), (2, "Ciepła"), (3, "Gorąca")])
        self.autoDetergent = self.boolean(wash, washHelper, "Automatyczne dozowanie &detergentu", "auto_detergent")
        self.rewashing = self.choice(wash, washHelper, "Automatyczne ponowne p&ranie:", "rewashing",
            [(0, "Wyłączone"), (1, "Tylko w dokładnym CleanGenius"), (2, "W obu trybach CleanGenius")])
        washHelper.addItem(wx.StaticText(wash, label="Ponowne pranie dotyczy CleanGenius i wykrywania zabrudzenia mopów."))
        dry, dryHelper = self.tab("Suszenie")
        self.autoDrying = self.boolean(dry, dryHelper, "&Automatyczne suszenie mopów", "auto_drying")
        self.dryingTime = self.choice(dry, dryHelper, "&Czas suszenia mopów:", "drying_time",
            [(2, "2 godziny"), (3, "3 godziny"), (4, "4 godziny")])
        maintenance, maintenanceHelper = self.tab("Konserwacja")
        self.maintenanceData = {}
        self.maintenanceInfo = maintenanceHelper.addLabeledControl("Ręczne czyszczenie podstawy:", wx.TextCtrl,
            value="Użyj Odśwież stan podstawy, aby sprawdzić gotowość robota.",
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(550, 100))
        self.maintenanceStart = maintenanceHelper.addItem(wx.Button(maintenance, label="Rozpocznij czyszczenie &podstawy"))
        self.maintenanceFinish = maintenanceHelper.addItem(wx.Button(maintenance, label="Zakończ i &wróć do stacji"))
        self.maintenanceRefresh = maintenanceHelper.addItem(wx.Button(maintenance, label="Odśwież stan pod&stawy"))
        self.maintenanceStart.Bind(wx.EVT_BUTTON, lambda event: self.onMaintenance("start"))
        self.maintenanceFinish.Bind(wx.EVT_BUTTON, lambda event: self.onMaintenance("finish"))
        self.maintenanceRefresh.Bind(wx.EVT_BUTTON, lambda event: self.onMaintenance("status"))
        self.station.SetSizer(stationSizer)
        self.pages.AddPage(self.station, "Stacja dokująca")
        self.carpet = CarpetSettingsPanel(self.pages)
        self.pages.AddPage(self.carpet, "Ustawienia sprzątania dywanów")
        self.floor = FloorSettingsPanel(self.pages)
        self.pages.AddPage(self.floor, "Ustawienia czyszczenia podłogi")
        self.extend = ExtendSettingsPanel(self.pages)
        self.pages.AddPage(self.extend, "Ustawienia MopExtend kierowanego AI")
        self.voice = VoiceSettingsPanel(self.pages)
        self.pages.AddPage(self.voice, "Język i głośność")
        self.more = MoreSettingsPanel(self.pages, controller, self.showMoreActionResult)
        self.pages.AddPage(self.more, "Więcej funkcji")
        self.accessories = AccessoriesPanel(self.pages, controller, self.showAccessoryResult)
        self.pages.AddPage(self.accessories, "Użycie akcesoriów")
        self.data = {"values": {}, "duration_blocked": True, "note": "Nie odczytano ustawień stacji."}
        self.original = {}
        self.note = helper.addLabeledControl("Informacje o ustawieniach:", wx.TextCtrl,
                                             style=wx.TE_READONLY | wx.TE_MULTILINE, size=(620, 100))
        self.feedback = helper.addLabeledControl("Ostatni komunikat:", wx.TextCtrl, style=wx.TE_READONLY)
        self.reloadButton = helper.addItem(wx.Button(self, label="&Odczytaj ponownie"))
        self.reloadButton.Bind(wx.EVT_BUTTON, self.onReload)
        buttons = wx.StdDialogButtonSizer()
        self.okButton = wx.Button(self, wx.ID_OK, label="OK")
        self.cancelButton = wx.Button(self, wx.ID_CANCEL, label="Anuluj")
        self.applyButton = wx.Button(self, wx.ID_APPLY, label="&Zastosuj")
        for button in (self.okButton, self.cancelButton, self.applyButton):
            buttons.AddButton(button)
        buttons.Realize()
        helper.addItem(buttons)
        self.okButton.Bind(wx.EVT_BUTTON, lambda event: self.onSave(True))
        self.applyButton.Bind(wx.EVT_BUTTON, lambda event: self.onSave(False))
        self.categories.Bind(wx.EVT_LISTBOX, self.onCategory)
        self.Bind(wx.EVT_CLOSE, self.onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self.onKey)
        self.SetSizerAndFit(sizer)
        self.SetMinSize(self.GetSize())
        self.showResult(result)
        controller.watch(self.refresh)
        self.refresh()
        wx.CallAfter(self.categories.SetFocus)

    def tab(self, title):
        panel = wx.Panel(self.tabs)
        sizer = wx.BoxSizer(wx.VERTICAL)
        panel.SetSizer(sizer)
        self.tabs.AddPage(panel, title)
        return panel, guiHelper.BoxSizerHelper(panel, sizer=sizer)

    def boolean(self, parent, helper, label, key):
        control = helper.addItem(wx.CheckBox(parent, label=label))
        self.booleans[key] = control
        control.Bind(wx.EVT_CHECKBOX, lambda event: self.refresh())
        return control

    def choice(self, parent, helper, label, key, options):
        control = helper.addLabeledControl(label, wx.Choice, choices=[name for code, name in options])
        self.choices[key] = (control, [code for code, name in options])
        return control

    def showResult(self, result):
        if not self or self.IsBeingDeleted():
            return
        if "station_settings" in result:
            self.data = result["station_settings"]
            self.original = dict(self.data["values"])
            for key, option_key, fallback in (
                ('empty_mode', 'empty_options', [(0, 'Wyłączone'), (1, 'Standardowe'), (2, 'Częściej'), (3, 'Rzadziej')]),
                ('wash_frequency', 'frequency_options', [(1, 'Według powierzchni'), (2, 'Według czasu'), (3, 'Po każdym pomieszczeniu')]),
            ):
                control, unused = self.choices[key]
                options = self.data.get(option_key) or fallback
                control.SetItems([label for code, label in options])
                self.choices[key] = (control, [code for code, label in options])
            for key, control in self.booleans.items():
                control.SetValue(self.original.get(key) == 1)
            for key, (control, codes) in self.choices.items():
                value = self.original.get(key)
                control.SetSelection(codes.index(value) if value in codes else wx.NOT_FOUND)
            self.washThreshold.SetValue(self.original.get("wash_threshold", 0))
            self.frequencySelection = self.original.get("wash_frequency")
            self.frequencyCache = ({self.frequencySelection: self.original["wash_threshold"]}
                                   if "wash_threshold" in self.original else {})
        if "carpet_settings" in result:
            self.carpet.setData(result["carpet_settings"])
        if "floor_settings" in result:
            self.floor.setData(result["floor_settings"])
        if "extend_settings" in result:
            self.extend.setData(result["extend_settings"])
        if "accessories" in result:
            self.accessories.setData(result["accessories"])
        if "voice_settings" in result:
            self.voice.setData(result["voice_settings"])
        if "more_settings" in result:
            self.more.setData(result["more_settings"])
        if "station_maintenance" in result:
            self.maintenanceData = result["station_maintenance"]
            self.maintenanceInfo.ChangeValue(self.maintenanceData["note"])
        self.onCategory(None)
        self.refresh()

    def onCategory(self, event):
        category = self.categories.GetSelection()
        self.pages.SetSelection(category)
        note = (self.data.get("note", "") if category == 0 else
                self.carpet.data.get("note", "Nie odczytano ustawień dywanów.") if category == 1 else
                self.floor.data.get("note", "Nie odczytano ustawień podłogi.") if category == 2 else
                self.extend.data.get("note", "Nie odczytano ustawień SideReach i MopExtend.") if category == 3 else
                self.voice.data.get("note", "Nie odczytano języka i głośności.") if category == 4 else
                self.more.data.get("note", "Nie odczytano Więcej funkcji.") if category == 5 else
                self.accessories.data.get("note", "Nie odczytano użycia akcesoriów."))
        self.note.ChangeValue(note)

    def frequency(self):
        control, codes = self.choices["wash_frequency"]
        index = control.GetSelection()
        return codes[index] if 0 <= index < len(codes) else None

    def onFrequency(self, event):
        if self.frequencySelection in (1, 2):
            self.frequencyCache[self.frequencySelection] = self.washThreshold.GetValue()
        frequency = self.frequency()
        bounds = self.data.get("wash_limits", {}).get(str(frequency))
        value = self.frequencyCache.get(frequency, 20 if frequency == 1 else 25)
        if bounds:
            value = max(bounds[0], min(bounds[1], value))
        self.washThreshold.SetValue(value if frequency in (1, 2) else 0)
        self.frequencySelection = frequency
        self.refresh()

    def refresh(self):
        if not self or self.IsBeingDeleted():
            return
        ready = not self.controller.busy and self.controller.connected and self.controller.selected is not None
        self.feedback.ChangeValue(self.controller.message)
        self.categories.Enable(ready)
        self.tabs.Enable(ready)
        for key, control in self.booleans.items():
            control.Enable(ready and key in self.original)
        for key, (control, codes) in self.choices.items():
            control.Enable(ready and key in self.original)
        washing = ready and "auto_wash" in self.original and self.autoWash.GetValue()
        manual = washing and not self.data.get("washing_blocked", True)
        self.smartWashing.Enable(manual and "smart_washing" in self.original)
        for key, control in (("wash_level", self.washLevel), ("temperature", self.temperature)):
            control.Enable(manual and (self.data.get('manual_washing_without_smart') or
                           ("smart_washing" in self.original and not self.smartWashing.GetValue()))
                           and key in self.original)
        self.washFrequency.Enable(washing and "wash_frequency" in self.original)
        frequency = self.frequency()
        bounds = self.data.get("wash_limits", {}).get(str(frequency))
        self.washThreshold.Enable(washing and "wash_threshold" in self.original and frequency in (1, 2) and bool(bounds))
        label = (f"Powrót co ile {'m²' if frequency == 1 else 'minut'} ({bounds[0]}–{bounds[1]}):"
                 if bounds else "Po każdym pomieszczeniu (próg 0):" if frequency == 3 else "Próg powrotu niedostępny:")
        self.thresholdLabel.SetLabel(label)
        self.washThreshold.SetName(label)
        self.dryingTime.Enable(ready and "drying_time" in self.original and not self.data["duration_blocked"]
                               and "auto_drying" in self.original and self.autoDrying.GetValue())
        self.maintenanceStart.Enable(ready and self.maintenanceData.get("can_start", False))
        self.maintenanceFinish.Enable(ready and self.maintenanceData.get("can_finish", False))
        self.maintenanceRefresh.Enable(ready)
        self.reloadButton.Enable(ready)
        self.carpet.refresh(ready)
        self.floor.refresh(ready)
        self.extend.refresh(ready)
        self.voice.refresh(ready)
        self.more.refresh(ready)
        self.accessories.refresh(ready)
        self.applyButton.Enable(ready and bool(self.original or self.carpet.original or self.floor.original or self.extend.original or self.voice.original or self.more.original))
        self.okButton.Enable(ready)
        self.cancelButton.Enable(not self.controller.busy)

    def changes(self):
        values = {}
        for key, control in self.booleans.items():
            if key in self.original and control.IsEnabled():
                values[key] = int(control.GetValue())
        for key, (control, codes) in self.choices.items():
            index = control.GetSelection()
            if key in self.original and control.IsEnabled() and 0 <= index < len(codes):
                values[key] = codes[index]
        if self.washFrequency.IsEnabled() and "wash_threshold" in self.original:
            values["wash_threshold"] = 0 if self.frequency() == 3 else self.washThreshold.GetValue()
        return {key: value for key, value in values.items() if value != self.original[key]}

    def onReload(self, event):
        self.controller.request("robot_settings", callback=self.showResult)

    def onSave(self, close):
        if self.controller.busy:
            return
        changes = self.changes()
        carpetChanges = self.carpet.changes()
        floorChanges = self.floor.changes()
        extendChanges = self.extend.changes()
        voiceChanges = self.voice.changes()
        moreChanges = self.more.changes()
        if not changes and not carpetChanges and not floorChanges and not extendChanges and not voiceChanges and not moreChanges:
            if close:
                self.EndModal(wx.ID_OK)
            else:
                self.feedback.ChangeValue("Brak zmian do zapisania.")
                self.feedback.SetFocus()
            return
        self.closeAfterSave = close
        if moreChanges or voiceChanges or extendChanges or floorChanges or (carpetChanges and self.floor.original):
            grouped = {key: value for key, value in (("station", changes), ("carpet", carpetChanges),
                                                    ("floor", floorChanges), ("extend", extendChanges), ("voice", voiceChanges), ("more", moreChanges)) if value}
            self.controller.request("save_robot_settings", changes=grouped,
                original={"station": dict(self.original), "carpet": dict(self.carpet.original),
                          "floor": dict(self.floor.original), "extend": dict(self.extend.original), "voice": dict(self.voice.original), "more": dict(self.more.original)}, callback=self.saved)
        elif changes and carpetChanges:
            self.controller.request("save_robot_settings", changes={"station": changes, "carpet": carpetChanges},
                original={"station": dict(self.original), "carpet": dict(self.carpet.original)}, callback=self.saved)
        elif carpetChanges:
            self.controller.request("save_carpet_settings", changes=carpetChanges,
                                    original=dict(self.carpet.original), callback=self.saved)
        else:
            self.controller.request("save_station_settings", changes=changes,
                                    original=dict(self.original), callback=self.saved)

    def showMoreActionResult(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.more.updateStatus(result.get("more_action_status", {}))
        self.feedback.ChangeValue(result.get("message", self.controller.message))
        self.feedback.SetFocus()

    def showAccessoryResult(self, result):
        if not self or self.IsBeingDeleted():
            return
        # Updating a counter must preserve pending settings in the other categories.
        self.showResult(result)
        self.accessories.firstControl().SetFocus()

    def onMaintenance(self, operation):
        self.controller.request("station_maintenance", operation=operation, callback=self.showMaintenanceResult)

    def showMaintenanceResult(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.maintenanceData = result["station_maintenance"]
        self.maintenanceInfo.ChangeValue(self.maintenanceData["note"])
        self.refresh()
        self.maintenanceInfo.SetFocus()
        self.maintenanceInfo.SetInsertionPoint(0)

    def saved(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.showResult(result)
        if self.closeAfterSave:
            self.EndModal(wx.ID_OK)
        else:
            self.feedback.SetFocus()

    def onClose(self, event):
        if self.controller.busy:
            event.Veto()
        else:
            self.EndModal(wx.ID_CANCEL)

    def onKey(self, event):
        if self.controller.busy and event.GetKeyCode() == wx.WXK_ESCAPE:
            return
        if not self.controller.busy and self.categories.GetSelection() == 5:
            if self.more.handleKey(event, self.categories):
                return
        if not self.controller.busy and self.categories.GetSelection() == 0:
            focus = wx.Window.FindFocus()
            code = event.GetKeyCode()
            if (code == wx.WXK_TAB and event.ControlDown() and not event.AltDown()
                    and (focus == self.tabs or (focus and self.tabs.IsDescendant(focus)))):
                self.tabs.SetFocus()
                self.tabs.AdvanceSelection(not event.ShiftDown())
                return
            if focus == self.tabs and code in (wx.WXK_LEFT, wx.WXK_RIGHT):
                self.tabs.AdvanceSelection(code == wx.WXK_RIGHT)
                self.tabs.SetFocus()
                return
            if code == wx.WXK_TAB and not event.ControlDown() and not event.AltDown():
                fields = ((self.emptyMode,), (self.autoWash, self.washFrequency, self.washThreshold,
                           self.smartWashing, self.washLevel, self.temperature, self.autoDetergent, self.rewashing),
                          (self.autoDrying, self.dryingTime), (self.maintenanceInfo,))[self.tabs.GetSelection()]
                first = next((control for control in fields if control.IsEnabled()), self.note)
                if focus == self.categories and not event.ShiftDown():
                    self.tabs.SetFocus()
                    return
                if focus == self.tabs:
                    (self.categories if event.ShiftDown() else first).SetFocus()
                    return
                if event.ShiftDown() and (focus == first or (focus and first.IsDescendant(focus))):
                    self.tabs.SetFocus()
                    return
        if (not self.controller.busy and self.categories.GetSelection() in (1, 2, 3, 4, 6)
                and event.GetKeyCode() == wx.WXK_TAB and not event.ControlDown() and not event.AltDown()):
            focus = wx.Window.FindFocus()
            panel = {1: self.carpet, 2: self.floor, 3: self.extend, 4: self.voice, 6: self.accessories}[self.categories.GetSelection()]
            first = panel.firstControl()
            if self.categories.GetSelection() == 6:
                reset = self.accessories.resetButton
                if focus == self.accessories.choice and not event.ShiftDown() and reset.IsEnabled():
                    reset.SetFocus()
                    return
                if focus == reset:
                    (self.accessories.choice if event.ShiftDown() else self.accessories.description).SetFocus()
                    return
                if focus == self.accessories.description and event.ShiftDown() and reset.IsEnabled():
                    reset.SetFocus()
                    return
            if focus == self.categories and not event.ShiftDown():
                first.SetFocus()
                return
            if event.ShiftDown() and focus == first:
                self.categories.SetFocus()
                return
        event.Skip()

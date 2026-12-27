"""Four native tabs with staged settings and explicit maintenance actions."""
import copy
import wx
from gui import guiHelper


class MoreSettingsPanel(wx.Panel):
    def __init__(self, parent, controller, callback):
        super().__init__(parent)
        self.controller = controller
        self.callback = callback
        self.ready = False
        self.controls = {}
        self.fields = []
        self.details = []
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.tabs = wx.Notebook(self)
        sizer.Add(self.tabs, 1, wx.EXPAND)
        self.SetSizer(sizer)
        dnd, helper = self.tab('Nie przeszkadzać')
        self.boolean(dnd, helper, 'Włącz Nie przeszkadzać', 'dnd_enabled')
        self.clock(dnd, helper, 'Początek Nie przeszkadzać (HH:MM):', 'dnd_start')
        self.clock(dnd, helper, 'Koniec Nie przeszkadzać (HH:MM):', 'dnd_end')
        self.boolean(dnd, helper, 'Blokuj wznowienie sprzątania w godzinach Nie przeszkadzać', 'dnd_no_resume')
        self.boolean(dnd, helper, 'Blokuj automatyczne opróżnianie w godzinach Nie przeszkadzać', 'dnd_no_empty')
        self.boolean(dnd, helper, 'Zmniejszaj głośność w godzinach Nie przeszkadzać', 'dnd_quiet')
        self.explain(dnd, helper, 'Harmonogram może przechodzić przez północ. Początek i koniec muszą być różne. '
                     'Blokada wznowienia w tych godzinach ma pierwszeństwo przed ustawieniem automatycznego wznowienia.')
        charging, helper = self.tab('Ładowanie')
        self.boolean(charging, helper, 'Ładowanie poza godzinami szczytu', 'peak_enabled')
        self.clock(charging, helper, 'Początek okna ładowania (HH:MM):', 'peak_start')
        self.clock(charging, helper, 'Koniec okna ładowania (HH:MM):', 'peak_end')
        self.explain(charging, helper, 'Ustaw godziny zgodnie ze swoją taryfą. Jest to oddzielny harmonogram od Nie przeszkadzać.')
        other, helper = self.tab('Pozostałe ustawienia')
        self.boolean(other, helper, 'Automatycznie wznawiaj sprzątanie po doładowaniu', 'resume')
        self.boolean(other, helper, 'Zabezpieczenie przed dziećmi', 'child_lock')
        self.explain(other, helper, 'Wznowienie dotyczy niedokończonego zadania po ładowaniu. '
                     'Nie uruchamia sprzątania w chwili zapisu. Blokada dziecięca dotyczy przycisków urządzenia.')
        maintenance, helper = self.tab('Konserwacja')
        self.locate = helper.addItem(wx.Button(maintenance, label='Lokalizuj robota'))
        self.empty = helper.addItem(wx.Button(maintenance, label='Opróżnij zbiornik wody robota'))
        self.fields[-1].extend((self.locate, self.empty))
        self.locate.Bind(wx.EVT_BUTTON, lambda event: self.onAction('locate'))
        self.empty.Bind(wx.EVT_BUTTON, lambda event: self.onAction('empty_robot_tank'))
        self.explain(maintenance, helper, 'Lokalizacja odtwarza komunikat robota. Opróżnienie dotyczy zbiornika wody w robocie. '
                     'Przyciski działają od razu, niezależnie od Zastosuj i OK. Opróżnienie wymaga osobnego potwierdzenia.')
        self.setData({})

    def tab(self, title):
        panel = wx.Panel(self.tabs)
        sizer = wx.BoxSizer(wx.VERTICAL)
        panel.SetSizer(sizer)
        self.tabs.AddPage(panel, title)
        self.fields.append([])
        return panel, guiHelper.BoxSizerHelper(panel, sizer=sizer)

    def boolean(self, parent, helper, label, key):
        control = helper.addItem(wx.CheckBox(parent, label=label))
        control.Bind(wx.EVT_CHECKBOX, lambda event: self.refresh(self.ready))
        self.controls[key] = control
        self.fields[-1].append(control)

    def clock(self, parent, helper, label, key):
        control = helper.addLabeledControl(label, wx.TextCtrl, size=(110, -1))
        self.controls[key] = control
        self.fields[-1].append(control)

    def explain(self, parent, helper, text):
        self.details.append(helper.addLabeledControl('Opis zakładki:', wx.TextCtrl, value=text,
            style=wx.TE_MULTILINE | wx.TE_READONLY, size=(620, 85)))

    def setData(self, data):
        self.data = data
        self.original = dict(data.get('values', {}))
        if self.original:
            self.original['_dnd_tasks'] = copy.deepcopy(data.get('dnd_tasks'))
            self.original['_peak_config'] = copy.deepcopy(data.get('peak_config'))
        for key, control in self.controls.items():
            if isinstance(control, wx.CheckBox):
                control.SetValue(self.original.get(key) == 1)
            else:
                control.ChangeValue(self.original.get(key, ''))
        self.refresh(self.ready)

    def refresh(self, ready):
        self.ready = ready
        self.tabs.Enable(ready)
        editable = ready and self.data.get('editable', False)
        for key, control in self.controls.items():
            enabled = editable and key in self.original
            if key in ('dnd_start', 'dnd_end', 'dnd_no_resume', 'dnd_no_empty', 'dnd_quiet'):
                enabled = enabled and 'dnd_enabled' in self.original and self.controls['dnd_enabled'].GetValue()
            if key in ('peak_start', 'peak_end'):
                enabled = enabled and 'peak_enabled' in self.original and self.controls['peak_enabled'].GetValue()
            control.Enable(enabled)
        self.locate.Enable(ready and self.data.get('locate_available', False))
        self.empty.Enable(ready and self.data.get('drain_available', False))

    def changes(self):
        values = {key: int(control.GetValue()) if isinstance(control, wx.CheckBox) else control.GetValue()
                  for key, control in self.controls.items() if control.IsEnabled()}
        return {key: value for key, value in values.items() if value != self.original.get(key)}

    def firstField(self):
        index = self.tabs.GetSelection()
        return next((control for control in self.fields[index] if control.IsEnabled()), self.details[index])

    def handleKey(self, event, categories):
        focus = wx.Window.FindFocus()
        code = event.GetKeyCode()
        if (code == wx.WXK_TAB and event.ControlDown() and not event.AltDown()
                and (focus == self.tabs or (focus and self.tabs.IsDescendant(focus)))):
            self.tabs.SetFocus()
            self.tabs.AdvanceSelection(not event.ShiftDown())
            return True
        if focus == self.tabs and code in (wx.WXK_LEFT, wx.WXK_RIGHT):
            self.tabs.AdvanceSelection(code == wx.WXK_RIGHT)
            self.tabs.SetFocus()
            return True
        if code == wx.WXK_TAB and not event.ControlDown() and not event.AltDown():
            first = self.firstField()
            if focus == categories and not event.ShiftDown():
                self.tabs.SetFocus()
                return True
            if focus == self.tabs:
                (categories if event.ShiftDown() else first).SetFocus()
                return True
            if event.ShiftDown() and focus == first:
                self.tabs.SetFocus()
                return True
        return False

    def onAction(self, operation):
        button = self.locate if operation == 'locate' else self.empty
        if self.controller.busy or not button.IsEnabled():
            return
        if operation == 'empty_robot_tank':
            with wx.MessageDialog(self, 'Czy na pewno chcesz opróżnić zbiornik wody w robocie? '
                    'Robot musi być gotowy w stacji. Poczekaj na zakończenie czynności. '
                    'Polecenie zadziała od razu, bez Zastosuj i OK.', 'Opróżnienie zbiornika robota',
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING) as dialog:
                if dialog.ShowModal() != wx.ID_YES:
                    button.SetFocus()
                    return
        self.controller.request('more_action', operation=operation, confirmed=operation == 'empty_robot_tank',
                                callback=self.callback)

    def updateStatus(self, status):
        # Never discard pending settings when executing a maintenance action.
        for key in ('drain_available', 'locate_available'):
            if key in status:
                self.data[key] = status[key]
        self.refresh(self.ready)

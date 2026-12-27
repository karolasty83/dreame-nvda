"""Staged floor preferences with native, labelled keyboard controls."""
import wx
from gui import guiHelper
from .backend.floor_settings import LABELS, RECLEANING


class FloorSettingsPanel(wx.Panel):
    def __init__(self, parent):
        super().__init__(parent)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.controls = {}
        self.controls['collision'] = helper.addItem(wx.CheckBox(self, label=LABELS['collision']))
        self.recleaning = helper.addLabeledControl(LABELS['recleaning'] + ':', wx.Choice,
                                                   choices=[label for code, label in RECLEANING])
        self.description = helper.addLabeledControl('Opis ponownego czyszczenia:', wx.TextCtrl,
            value='Dodatkowe mopowanie zabrudzonych obszarów w CleanGenius. Nie zmienia liczby cykli całego domu.',
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(620, 65))
        for key in ('auto_mount', 'direction', 'stains'):
            self.controls[key] = helper.addItem(wx.CheckBox(self, label=LABELS[key]))
        self.SetSizer(sizer)
        self.setData({})

    def setData(self, data):
        self.data = data
        self.original = dict(data.get('values', {}))
        for key, control in self.controls.items():
            control.SetValue(self.original.get(key) == 1)
        value = self.original.get('recleaning')
        self.recleaning.SetSelection(value if type(value) is int and value in (0, 1, 2) else wx.NOT_FOUND)

    def refresh(self, ready):
        enabled = self.data.get('enabled', {})
        for key, control in self.controls.items():
            control.Enable(ready and enabled.get(key, False) and key in self.original)
        self.recleaning.Enable(ready and enabled.get('recleaning', False) and 'recleaning' in self.original)

    def changes(self):
        values = {key: int(control.GetValue()) for key, control in self.controls.items() if control.IsEnabled()}
        selected = self.recleaning.GetSelection()
        if self.recleaning.IsEnabled() and selected in (0, 1, 2):
            values['recleaning'] = selected
        return {key: value for key, value in values.items() if value != self.original.get(key)}

    def firstControl(self):
        return next((control for control in (self.controls['collision'], self.recleaning, self.description)
                     if control.IsEnabled()), self.description)

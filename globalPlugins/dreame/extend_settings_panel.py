"""Accessible SideReach/MopExtend preferences, staged until Apply."""
import wx
from gui import guiHelper
from .backend.extend_settings import LABELS, FREQUENCIES


class ExtendSettingsPanel(wx.Panel):
    def __init__(self, parent):
        super().__init__(parent)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.controls = {}
        for key in ('side', 'mop'):
            self.controls[key] = helper.addItem(wx.CheckBox(self, label=LABELS[key]))
        self.frequency = helper.addLabeledControl(LABELS['frequency'] + ':', wx.Choice,
                                                  choices=[label for code, label, description in FREQUENCIES])
        self.description = helper.addLabeledControl('Opis częstotliwości:', wx.TextCtrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY, size=(620, 70))
        for key in ('gaps', 'furniture'):
            self.controls[key] = helper.addItem(wx.CheckBox(self, label=LABELS[key]))
        self.frequency.Bind(wx.EVT_CHOICE, self.onFrequency)
        self.controls['mop'].Bind(wx.EVT_CHECKBOX, lambda event: self.refresh(self.ready))
        self.SetSizer(sizer)
        self.ready = False
        self.setData({})

    def setData(self, data):
        self.data = data
        self.original = dict(data.get('values', {}))
        for key, control in self.controls.items():
            control.SetValue(self.original.get(key) == 1)
        codes = [code for code, label, description in FREQUENCIES]
        value = self.original.get('frequency')
        self.frequency.SetSelection(codes.index(value) if value in codes else wx.NOT_FOUND)
        self.onFrequency(None)
        self.refresh(self.ready)

    def onFrequency(self, event):
        index = self.frequency.GetSelection()
        self.description.ChangeValue(FREQUENCIES[index][2] if 0 <= index < len(FREQUENCIES)
                                     else 'Nie odczytano częstotliwości wysuwania.')

    def refresh(self, ready):
        self.ready = ready
        editable = ready and self.data.get('editable', False)
        for key, control in self.controls.items():
            control.Enable(editable and key in self.original and (key not in ('gaps', 'furniture') or
                ('mop' in self.original and self.controls['mop'].GetValue())))
        self.frequency.Enable(editable and 'frequency' in self.original)

    def changes(self):
        values = {key: int(control.GetValue()) for key, control in self.controls.items() if control.IsEnabled()}
        index = self.frequency.GetSelection()
        if self.frequency.IsEnabled() and 0 <= index < len(FREQUENCIES):
            values['frequency'] = FREQUENCIES[index][0]
        return {key: value for key, value in values.items() if value != self.original.get(key)}

    def firstControl(self):
        return next((control for control in (self.controls['side'], self.controls['mop'], self.frequency)
                     if control.IsEnabled()), self.description)

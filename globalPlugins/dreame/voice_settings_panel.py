"""Native volume slider; local NVDA feedback never sends robot commands."""
import wx
import ui
from gui import guiHelper


class VoiceSettingsPanel(wx.Panel):
    def __init__(self, parent):
        super().__init__(parent)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.language = helper.addLabeledControl('Aktualny język komunikatów:', wx.TextCtrl, style=wx.TE_READONLY)
        self.slider = helper.addLabeledControl('&Głośność komunikatów robota:', wx.Slider,
            value=0, minValue=0, maxValue=100, style=wx.SL_HORIZONTAL, size=(360, -1))
        self.slider.SetLineSize(1)
        self.slider.SetPageSize(10)
        self.level = helper.addItem(wx.StaticText(self, label=''))
        self.slider.Bind(wx.EVT_KEY_DOWN, self.onKey)
        self.slider.Bind(wx.EVT_SLIDER, lambda event: self.update(True))
        self.SetSizer(sizer)
        self.setData({})

    def setData(self, data):
        self.data = data
        self.original = dict(data.get('values', {}))
        language = data.get('language')
        self.language.ChangeValue('Polski (PL)' if language == 'PL' else language or 'Brak odczytu pakietu głosowego.')
        self.slider.SetValue(self.original.get('volume', 0))
        self.update()

    def update(self, announce=False):
        message = f'Głośność {self.slider.GetValue()} procent' if 'volume' in self.original else 'Nie odczytano głośności.'
        self.level.SetLabel(message)
        if announce:
            ui.message(message)

    def onKey(self, event):
        if event.GetKeyCode() in (wx.WXK_UP, wx.WXK_DOWN):
            self.slider.SetValue(max(0, min(100, self.slider.GetValue() + (1 if event.GetKeyCode() == wx.WXK_UP else -1))))
            self.update(True)
        else:
            event.Skip()

    def refresh(self, ready):
        self.slider.Enable(ready and 'volume' in self.original)

    def changes(self):
        value = self.slider.GetValue()
        return {'volume': value} if self.slider.IsEnabled() and value != self.original.get('volume') else {}

    def firstControl(self):
        return self.slider if self.slider.IsEnabled() else self.language

"""Native slider with exact spoken levels and explicit Up/Down direction."""
import wx
import ui
from .backend.moisture import valid


class MoistureControl:
    def __init__(self, parent, helper, value):
        self.available = valid(value)
        self.slider = helper.addLabeledControl("&Nawilżenie mopów:", wx.Slider,
            value=value if self.available else 1, minValue=1, maxValue=32,
            style=wx.SL_HORIZONTAL, size=(320, -1))
        self.slider.SetLineSize(1)
        self.slider.SetPageSize(4)
        self.text = helper.addItem(wx.StaticText(parent, label=""))
        self.slider.Bind(wx.EVT_KEY_DOWN, self.onKey)
        self.slider.Bind(wx.EVT_SLIDER, self.onSlide)
        self.slider.Bind(wx.EVT_SET_FOCUS, self.onFocus)
        self.enable(True)
        self.update()

    def enable(self, enabled):
        self.slider.Enable(enabled and self.available)

    def update(self, announce=False):
        message = f"Poziom {self.slider.GetValue()} z 32" if self.available else "Nie odczytano nawilżenia mopów."
        self.text.SetLabel(message)
        if announce:
            ui.message(message)

    def onFocus(self, event):
        # Native Windows sliders may expose percentages to screen readers.
        # Always supplement focus with the actual robot level, without percent units.
        self.update(announce=True)
        event.Skip()

    def onSlide(self, event):
        self.update(announce=True)

    def onKey(self, event):
        code = event.GetKeyCode()
        if code in (wx.WXK_UP, wx.WXK_DOWN):
            value = max(1, min(32, self.slider.GetValue() + (1 if code == wx.WXK_UP else -1)))
            self.slider.SetValue(value)
            self.update(announce=True)
        else:
            event.Skip()

    def value(self):
        return self.slider.GetValue()

"""Native keyboard controls for carpet preferences staged until Apply."""
import wx
from gui import guiHelper
from .backend.carpet_settings import LABELS


class CarpetSettingsPanel(wx.Panel):
    def __init__(self, parent):
        super().__init__(parent)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.strategy = helper.addLabeledControl("&Sposób traktowania dywanów:", wx.Choice, choices=[])
        self.description = helper.addLabeledControl("Opis wybranej opcji:", wx.TextCtrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY, size=(600, 90))
        self.controls = {}
        for key in ("carpets_first", "boost", "intensive", "side_brush"):
            self.controls[key] = helper.addItem(wx.CheckBox(self, label=LABELS[key]))
        self.strategy.Bind(wx.EVT_CHOICE, self.onStrategy)
        self.SetSizer(sizer)
        self.ready = False
        self.setData({})

    def setData(self, data):
        self.data = data
        self.original = dict(data.get("values", {}))
        self.options = data.get("options", [])
        self.strategy.SetItems([item["label"] for item in self.options])
        codes = [item["id"] for item in self.options]
        value = self.original.get("strategy")
        self.strategy.SetSelection(codes.index(value) if value in codes else wx.NOT_FOUND)
        for key, control in self.controls.items():
            control.SetValue(self.original.get(key) == 1)
        self.onStrategy(None)

    def selected(self):
        index = self.strategy.GetSelection()
        return self.options[index]["id"] if 0 <= index < len(self.options) else None

    def onStrategy(self, event):
        index = self.strategy.GetSelection()
        self.description.ChangeValue(self.options[index]["description"] if 0 <= index < len(self.options)
                                     else "Nie odczytano sposobu traktowania dywanów.")
        self.refresh(self.ready)

    def refresh(self, ready):
        self.ready = ready
        editable = ready and self.data.get("editable", False) and "strategy" in self.original
        self.strategy.Enable(editable)
        for key, control in self.controls.items():
            control.Enable(editable and self.selected() not in (None, 1, 6) and key in self.original)

    def changes(self):
        values = {}
        if self.strategy.IsEnabled() and self.selected() is not None:
            values["strategy"] = self.selected()
        for key, control in self.controls.items():
            if control.IsEnabled():
                values[key] = int(control.GetValue())
        return {key: value for key, value in values.items() if value != self.original.get(key)}

    def firstControl(self):
        return self.strategy if self.strategy.IsEnabled() else self.description

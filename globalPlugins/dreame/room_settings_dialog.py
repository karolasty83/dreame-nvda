"""Edit a single room in a cleaning plan; OK only changes the local form."""
import wx
from gui import guiHelper
from .backend.cleaning import MODE_NAMES, SUCTION_NAMES, ROUTE_NAMES, route_choices
from .backend.room_routes import room_route
from .backend.moisture import room_level
from .moisture_control import MoistureControl


class RoomSettingsDialog(wx.Dialog):
    def __init__(self, parent, settings):
        super().__init__(parent, title="Ustawienia pomieszczenia — " + settings["name"])
        self.settings = dict(settings)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.mode = helper.addLabeledControl("&Rodzaj sprzątania:", wx.Choice,
                                             choices=[MODE_NAMES[index] for index in range(3)])
        self.mode.SetSelection(settings["mode"])
        self.suction = helper.addLabeledControl("&Siła ssania:", wx.Choice, choices=list(SUCTION_NAMES.values()))
        self.suction.SetSelection(settings["suction"])
        self.moisture = MoistureControl(self, helper, settings.get("wetness", room_level(settings["original"])))
        self.cycles = helper.addLabeledControl("&Liczba cykli:", wx.Choice, choices=["1", "2", "3"])
        self.cycles.SetSelection(settings["cycles"] - 1)
        self.savedRoute = room_route(settings["original"])
        self.routeAvailable = settings.get("route_supported", True) and self.savedRoute is not None
        self.routeCodes = [None]
        self.route = helper.addLabeledControl("Rodzaj &przejazdu:", wx.Choice,
            choices=["Zachowaj zapisane ustawienie"])
        self.route.SetSelection(0)
        self.routeInfo = helper.addItem(wx.StaticText(self, label="Odczytany rodzaj przejazdu: " +
            ROUTE_NAMES.get(self.savedRoute, "Nie ustawiono" if self.savedRoute == 0 else "Nie odczytano") + "."))
        self.pendingRoute = settings.get("cleaning_route", self.savedRoute)
        helper.addItem(wx.StaticText(self, label="Dodatkowe maksymalne ssanie jest niedostępne w ustawieniach osobnych.\n"
            "OK zmienia plan. Zapis do robota nastąpi dopiero po Rozpocznij sprzątanie."))
        helper.addItem(self.CreateButtonSizer(wx.OK | wx.CANCEL))
        self.mode.Bind(wx.EVT_CHOICE, self.onMode)
        self.onMode()
        self.SetSizerAndFit(sizer)
        wx.CallAfter(self.mode.SetFocus)

    def onMode(self, event=None):
        self.suction.Enable(self.mode.GetSelection() != 1)
        self.moisture.enable(self.mode.GetSelection() != 0)
        first = not getattr(self, "routeInitialized", False)
        previous = self.pendingRoute if first else self.routeCodes[self.route.GetSelection()]
        self.routeCodes = [None] + route_choices(self.mode.GetSelection())
        self.route.SetItems(["Zachowaj zapisane ustawienie"] + [ROUTE_NAMES[code] for code in self.routeCodes[1:]])
        selected = previous if previous in self.routeCodes else (None if first else 1)
        self.route.SetSelection(self.routeCodes.index(selected))
        self.route.Enable(self.routeAvailable)
        self.routeInitialized = True

    def result(self):
        result = dict(self.settings, mode=self.mode.GetSelection(), cycles=self.cycles.GetSelection() + 1,
                      suction=self.settings["original"][0] if self.mode.GetSelection() == 1 else self.suction.GetSelection())
        result.pop("wetness", None)
        if self.moisture.available and self.mode.GetSelection() != 0:
            result["wetness"] = self.moisture.value()
        result.pop("cleaning_route", None)
        route = self.routeCodes[self.route.GetSelection()]
        if self.routeAvailable and route is not None and route != self.savedRoute:
            result["cleaning_route"] = route
        return result

"""NVDA settings category and keyboard-accessible Dreame control dialog."""
import threading
import weakref

import config
import globalPluginHandler
import globalVars
import gui
from NVDAState import WritePaths
from gui import guiHelper
from gui.settingsDialogs import SettingsPanel, NVDASettingsDialog
from scriptHandler import script
import ui
import wx

from .runtime import Connection, ConnectionError
from .credentials import encrypt, decrypt
from .settings import SettingsStore, SettingsError, defaults

_controller = None
_settings = None
REGIONS = ["eu", "cn", "us", "ru", "sg", "kr"]
REGION_NAMES = ["Europa", "Chiny", "USA", "Rosja", "Singapur", "Korea"]


def saved_credentials():
    settings = _settings.load()
    try:
        password = decrypt(settings["password"])
    except Exception:
        raise RuntimeError("Nie można odczytać zapamiętanego hasła. Wpisz je ponownie w ustawieniach Dreame.") from None
    return settings["username"], password, settings["region"]


class Controller:
    def __init__(self):
        self.connection = None
        self.busy = False
        self.connected = False
        self.devices = []
        self.selected = None
        self.message = "Nie połączono. Uzupełnij konto w ustawieniach NVDA, w kategorii Dreame."
        self.listeners = []
        self.closed = False
        self.generation = 0
        self.retry_available = False
        self.diagnostics = {}

    def watch(self, listener):
        self.listeners.append(weakref.WeakMethod(listener))

    def notify(self, speak=False):
        self.listeners = [ref for ref in self.listeners if ref() is not None]
        for ref in self.listeners:
            ref()()
        if speak:
            ui.message(self.message)
            self.focus_message()

    def focus_message(self):
        if self.busy or self.closed or not self.listeners:
            return
        window = wx.GetActiveWindow()
        if window is None or window.IsBeingDeleted():
            return
        # Only move focus within a Dreame window that observes this controller.
        if not any(getattr(ref(), '__self__', None) is window for ref in self.listeners):
            return
        report = getattr(window, 'report', None)
        if isinstance(report, wx.TextCtrl) and wx.Window.FindFocus() is report:
            report.SetInsertionPoint(0)
            return
        for name in ('feedback', 'status', 'report'):
            field = getattr(window, name, None)
            if (isinstance(field, wx.TextCtrl) and field.IsShownOnScreen()
                    and field.IsEnabled() and field.GetValue() == self.message):
                field.SetFocus()
                field.SetInsertionPoint(0)
                return

    def connect(self, username, password, region):
        if self.busy:
            ui.message("Trwa poprzednia operacja.")
            return
        if not username.strip() or not password:
            self.connection_failed("Wpisz login i zapamiętaj hasło w ustawieniach NVDA, w kategorii Dreame. Zapisz dane przez Zastosuj lub OK.")
            return
        self.generation += 1
        self.retry_available = False
        if self.connection:
            self.connection.stop()
        self.connection = Connection()
        self.connected = False
        self.devices = []
        self.selected = None
        connection = self.connection

        def work():
            connection.start()
            return connection.call({"method": "connect", "username": username.strip(),
                                "password": password, "region": region,
                                "config_directory": str(_settings.path.parent)})
        self.submit(work, "Łączenie z Dreame Home…", connecting=True)

    def request(self, method, callback=None, **fields):
        if self.busy:
            ui.message("Trwa poprzednia operacja.")
            return
        if not self.connected or not self.connection:
            self.message = "Brak połączenia. Użyj Ponów połączenie lub otwórz panel ponownie."
            self.notify(True)
            return
        connection = self.connection
        if method == "select":
            self.selected = None
        self.submit(lambda: connection.call({"method": method, **fields}), "Oczekiwanie na odpowiedź robota…",
                    callback=callback)

    def submit(self, function, message, connecting=False, callback=None):
        if self.closed:
            return
        if self.busy:
            ui.message("Trwa poprzednia operacja.")
            return
        self.busy = True
        generation = self.generation
        self.message = message
        self.notify(True)

        def worker():
            try:
                result, error = function(), None
            except ConnectionError as exc:
                result, error = None, str(exc)
            except Exception:
                result, error = None, "Błąd modułu Dreame. Otwórz panel ponownie. Polecenia nie powtórzono."
            wx.CallAfter(self.complete, result, error, connecting, callback, generation)
        threading.Thread(target=worker, daemon=True, name="Dreame operation").start()

    def complete(self, result, error, connecting, callback=None, generation=None):
        if self.closed or generation != self.generation:
            return
        self.busy = False
        if error:
            self.message = error
            if connecting or (self.connection and self.connection.stopped.is_set()):
                self.connected = False
                self.retry_available = True
                self.devices = []
                self.selected = None
                if self.connection:
                    self.connection.stop()
        else:
            if 'diagnostics' in result:
                self.diagnostics = result['diagnostics']
            if connecting:
                self.connected = True
                self.retry_available = False
                self.devices = result["devices"]
            if "selected" in result:
                self.selected = result["selected"]
            self.message = result["message"]
            if connecting and self.selected is None:
                self.message += " W panelu wybierz robota i naciśnij Wybierz robota."
        self.notify(True)
        if not error and callback:
            wx.CallAfter(self.run_callback, generation, callback, result)

    def run_callback(self, generation, callback, result):
        if not self.closed and generation == self.generation:
            callback(result)
            if not self.closed and generation == self.generation:
                self.focus_message()

    def connection_failed(self, message):
        self.disconnect(speak=False)
        self.retry_available = True
        self.message = message
        self.notify(True)

    def disconnect(self, speak=True):
        self.generation += 1
        connection, self.connection = self.connection, None
        if connection:
            connection.stop()
        self.busy = False
        self.retry_available = False
        self.connected = False
        self.devices = []
        self.selected = None
        self.message = "Rozłączono."
        self.notify(speak)

    def terminate(self):
        self.closed = True
        self.listeners.clear()
        if self.connection:
            self.connection.stop()


class DreameSettings(SettingsPanel):
    title = "Dreame"

    def makeSettings(self, sizer):
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        try:
            settings = _settings.load()
        except SettingsError as error:
            settings = defaults()
            _controller.message = str(error)
        self.username = helper.addLabeledControl("&Login do Dreame Home:", wx.TextCtrl,
                                                value=settings["username"])
        try:
            password = decrypt(settings["password"])
        except Exception:
            password = ""
        self.password = helper.addLabeledControl("&Hasło:", wx.TextCtrl, value=password, style=wx.TE_PASSWORD)
        self.remember = helper.addItem(wx.CheckBox(self, label="&Zapamiętaj hasło zaszyfrowane przez Windows"))
        self.remember.SetValue(bool(settings["password"]))
        self.region = helper.addLabeledControl("&Region konta:", wx.Choice, choices=REGION_NAMES)
        self.region.SetSelection(REGIONS.index(settings["region"]) if settings["region"] in REGIONS else 0)
        self.status = helper.addLabeledControl("Stan połączenia:", wx.TextCtrl,
                                              style=wx.TE_READONLY | wx.TE_MULTILINE)
        _controller.watch(self.refresh)
        self.refresh()

    def refresh(self):
        if not self or self.IsBeingDeleted():
            return
        self.status.ChangeValue(_controller.message)

    def isValid(self):
        try:
            self.protected = encrypt(self.password.GetValue()) if self.remember.GetValue() else ""
        except Exception:
            gui.messageBox("Nie udało się zaszyfrować hasła. Możesz wyłączyć zapamiętywanie hasła.",
                           "Dreame", wx.OK | wx.ICON_ERROR, parent=self)
            return False
        return True

    def onSave(self):
        try:
            _settings.save({"username": self.username.GetValue().strip(),
                            "password": self.protected,
                            "region": REGIONS[self.region.GetSelection()]})
        except SettingsError as error:
            gui.messageBox(str(error), "Dreame", wx.OK | wx.ICON_ERROR, parent=self)
            raise ValueError("Nie udało się zapisać ustawień Dreame.") from None


class ControlDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Dreame — sterowanie robotem", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.status = helper.addLabeledControl("&Stan i ostatni komunikat:", wx.TextCtrl,
                                              style=wx.TE_READONLY | wx.TE_MULTILINE, size=(500, 110))
        self.devices = helper.addLabeledControl("&Robot:", wx.Choice, choices=[])
        self.selectButton = helper.addItem(wx.Button(self, label="&Wybierz robota"))
        self.selectButton.Bind(wx.EVT_BUTTON, self.onSelect)
        self.retryButton = helper.addItem(wx.Button(self, label="&Ponów połączenie"))
        self.retryButton.Bind(wx.EVT_BUTTON, self.onConnect)
        self.wizardButton = helper.addItem(wx.Button(self, label="Kreator sprzątania… (Ctrl+K)"))
        self.wizardButton.Bind(wx.EVT_BUTTON, self.onWizard)
        self.schedulesButton = helper.addItem(wx.Button(self, label="&Harmonogram zadań…"))
        self.schedulesButton.Bind(wx.EVT_BUTTON, self.onSchedules)
        self.historyButton = helper.addItem(wx.Button(self, label="Historia sprzątania… (Ctrl+H)"))
        self.historyButton.Bind(wx.EVT_BUTTON, self.onHistory)
        self.statisticsButton = helper.addItem(wx.Button(self, label="Statystyki… (Ctrl+S)"))
        self.statisticsButton.Bind(wx.EVT_BUTTON, self.onStatistics)
        self.mapsButton = helper.addItem(wx.Button(self, label="&Mapy…"))
        self.mapsButton.Bind(wx.EVT_BUTTON, self.onMaps)
        self.dockButton = helper.addItem(wx.Button(self, label="Stacja &dokująca…"))
        self.dockButton.Bind(wx.EVT_BUTTON, self.onDock)
        self.robotSettingsButton = helper.addItem(wx.Button(self, label="&Ustawienia robota…"))
        self.robotSettingsButton.Bind(wx.EVT_BUTTON, self.onRobotSettings)
        self.locateButton = helper.addItem(wx.Button(self, label="Zlokalizuj robota (Ctrl+L)"))
        self.locateButton.Bind(wx.EVT_BUTTON, self.onLocate)
        self.actions = []
        for label, method, fields in [
            ("&Odczytaj stan i baterię", "status", {}),
            ("Rozpocznij lub wz&nów sprzątanie", "action", {"command": "2"}),
            ("W&strzymaj sprzątanie", "action", {"command": "3"}),
            ("Wróć do s&tacji", "action", {"command": "4"}),
            ("Opróżnij po&jemnik do worka w stacji", "action", {"command": "5"}),
        ]:
            button = helper.addItem(wx.Button(self, label=label))
            button.Bind(wx.EVT_BUTTON, lambda evt, m=method, f=fields: _controller.request(m, **f))
            self.actions.append(button)
        close = helper.addItem(wx.Button(self, wx.ID_CLOSE, label="Zam&knij panel"))
        close.Bind(wx.EVT_BUTTON, self.onClose)
        self.Bind(wx.EVT_CLOSE, self.onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self.onKey)
        self.SetSizerAndFit(sizer)
        self.SetMinSize(self.GetSize())
        _controller.watch(self.refresh)
        self.refresh()

    def onKey(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.onClose(event)
        elif event.GetKeyCode() == ord('L') and event.ControlDown() and not event.AltDown() and not event.ShiftDown():
            self.onLocate(event)
        elif event.GetKeyCode() == ord('S') and event.ControlDown() and not event.AltDown() and not event.ShiftDown():
            self.onStatistics(event)
        elif event.GetKeyCode() == ord('K') and event.ControlDown() and not event.AltDown() and not event.ShiftDown():
            self.onWizard(event)
        elif event.GetKeyCode() == ord('H') and event.ControlDown() and not event.AltDown() and not event.ShiftDown():
            self.onHistory(event)
        else:
            event.Skip()

    def onClose(self, event):
        self.Hide()
        _controller.disconnect(speak=False)

    def onConnect(self, event):
        try:
            _controller.connect(*saved_credentials())
        except RuntimeError as error:
            _controller.connection_failed(str(error))

    def onLocate(self, event):
        if self.locateButton.IsEnabled():
            _controller.request("action", command="6")

    def onSelect(self, event):
        index = self.devices.GetSelection()
        if index != wx.NOT_FOUND:
            _controller.request("select", device=_controller.devices[index]["id"])

    def onWizard(self, event):
        if self.wizardButton.IsEnabled():
            _controller.request("cleaning_options", callback=self.showWizard)

    def onSchedules(self, event):
        _controller.request("schedules", callback=self.showSchedules)

    def onHistory(self, event):
        if self.historyButton.IsEnabled():
            _controller.request("history", callback=self.showHistory)

    def onStatistics(self, event):
        if self.statisticsButton.IsEnabled():
            _controller.request("statistics", callback=self.showStatistics)

    def showStatistics(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .statistics_dialog import StatisticsDialog
        with StatisticsDialog(self, result['statistics']) as dialog:
            dialog.ShowModal()
        if self and not self.IsBeingDeleted() and self.IsShown():
            self.statisticsButton.SetFocus()

    def onMaps(self, event):
        if self.mapsButton.IsEnabled():
            _controller.request("maps", callback=self.showMaps)

    def showMaps(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .maps_dialog import MapsDialog
        with MapsDialog(self, _controller, result) as dialog:
            dialog.ShowModal()
        if self and not self.IsBeingDeleted() and self.IsShown():
            self.mapsButton.SetFocus()

    def showHistory(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .history_dialog import HistoryDialog
        with HistoryDialog(self, _controller, result) as dialog:
            dialog.ShowModal()
        if self and not self.IsBeingDeleted() and self.IsShown():
            self.historyButton.SetFocus()

    def showSchedules(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .schedules_dialog import SchedulesDialog
        with SchedulesDialog(self, _controller, result) as dialog:
            dialog.ShowModal()
        self.schedulesButton.SetFocus()

    def onDock(self, event):
        _controller.request("dock_status", callback=self.showDock)

    def onRobotSettings(self, event):
        _controller.request("robot_settings", callback=self.showRobotSettings)

    def showRobotSettings(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .robot_settings_dialog import RobotSettingsDialog
        with RobotSettingsDialog(self, _controller, result) as dialog:
            dialog.ShowModal()
        self.robotSettingsButton.SetFocus()

    def showDock(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .dock_dialog import DockDialog
        with DockDialog(self, _controller, result) as dialog:
            dialog.ShowModal()
        self.dockButton.SetFocus()

    def showWizard(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown() or _controller.closed:
            return
        from .wizard import CleaningWizard
        with CleaningWizard(self, result["options"]) as wizard:
            if wizard.ShowModal() == wx.ID_OK:
                _controller.request("start_cleaning", plan=wizard.plan())
        (self.wizardButton if self.wizardButton.IsEnabled() else self.status).SetFocus()

    def refresh(self):
        if not self or self.IsBeingDeleted():
            return
        self.status.ChangeValue(_controller.message)
        from .device_labels import device_label
        labels = [device_label(device) for device in _controller.devices]
        if list(self.devices.GetItems()) != labels:
            self.devices.SetItems(labels)
            if labels:
                self.devices.SetSelection(0)
        if _controller.selected:
            for i, device in enumerate(_controller.devices):
                if device["id"] == _controller.selected:
                    self.devices.SetSelection(i)
        idle = not _controller.busy
        retry = _controller.retry_available and not _controller.connected
        if self.retryButton.IsShown() != retry:
            self.retryButton.Show(retry)
            self.Layout()
        self.retryButton.Enable(idle and retry)
        self.devices.Enable(idle and _controller.connected)
        self.selectButton.Enable(idle and _controller.connected and bool(labels))
        self.wizardButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.schedulesButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.historyButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.statisticsButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.mapsButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.dockButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.robotSettingsButton.Enable(idle and _controller.connected and _controller.selected is not None)
        self.locateButton.Enable(idle and _controller.connected and _controller.selected is not None)
        for button in self.actions:
            button.Enable(idle and _controller.connected and _controller.selected is not None)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    scriptCategory = "Dreame"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.active = not globalVars.appArgs.secure
        self.dialog = None
        if not self.active:
            return
        global _controller, _settings
        _controller = Controller()
        _settings = SettingsStore(WritePaths.addonsDir)
        try:
            _settings.migrate(config.conf.get("dreame", {}))
        except SettingsError as error:
            _controller.message = str(error)
        NVDASettingsDialog.categoryClasses.append(DreameSettings)
        tools = gui.mainFrame.sysTrayIcon.toolsMenu
        self.menuItem = tools.Append(wx.ID_ANY, "Dreame")
        gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self.showPanel, self.menuItem)

    @script(description="Otwiera główne okno Dreame")
    def script_showPanel(self, gesture):
        if self.active:
            wx.CallAfter(self.showPanel)

    def showPanel(self, event=None):
        if not self.active:
            return
        gui.mainFrame.prePopup()
        try:
            if self.dialog is None:
                self.dialog = ControlDialog(gui.mainFrame)
            opening = not self.dialog.IsShown()
            self.dialog.Show()
            self.dialog.Raise()
            self.dialog.status.SetFocus()
            if opening:
                self.dialog.onConnect(None)
        finally:
            gui.mainFrame.postPopup()

    def terminate(self):
        if self.active:
            _controller.terminate()
            if DreameSettings in NVDASettingsDialog.categoryClasses:
                NVDASettingsDialog.categoryClasses.remove(DreameSettings)
            gui.mainFrame.sysTrayIcon.Unbind(wx.EVT_MENU, handler=self.showPanel, source=self.menuItem)
            gui.mainFrame.sysTrayIcon.toolsMenu.DestroyItem(self.menuItem)
            if self.dialog:
                self.dialog.Destroy()
        super().terminate()

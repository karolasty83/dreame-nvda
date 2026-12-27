"""Accessible dock status and explicit mop washing/drying controls."""
import wx
from gui import guiHelper


class DockDialog(wx.Dialog):
    def __init__(self, parent, controller, result):
        super().__init__(parent, title="Stacja dokująca",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.controller = controller
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.report = helper.addLabeledControl("&Stan zbiorników i detergentu:", wx.TextCtrl,
                                               style=wx.TE_READONLY | wx.TE_MULTILINE, size=(600, 250))
        self.feedback = helper.addLabeledControl("Ostatni komunikat:", wx.TextCtrl, style=wx.TE_READONLY)
        self.refreshButton = helper.addItem(wx.Button(self, label="&Odśwież stan"))
        self.refreshButton.Bind(wx.EVT_BUTTON, self.onRefresh)
        self.operationButtons = []
        for label, operation in (("&Suszenie mopów", "start_drying"),
                                 ("&Pranie mopów", "wash_mops"),
                                 ("Zatrzymaj suszenie &mopów", "stop_drying")):
            button = helper.addItem(wx.Button(self, label=label))
            button.Bind(wx.EVT_BUTTON, lambda event, code=operation: self.onOperation(code))
            self.operationButtons.append(button)
        close = helper.addItem(wx.Button(self, wx.ID_CANCEL, label="&Zamknij"))
        self.SetSizerAndFit(sizer)
        self.SetMinSize(self.GetSize())
        controller.watch(self.refresh)
        self.showResult(result, focus=False)
        self.refresh()
        wx.CallAfter(self.report.SetFocus)

    def refresh(self):
        if not self or self.IsBeingDeleted():
            return
        self.feedback.ChangeValue(self.controller.message)
        self.refreshButton.Enable(not self.controller.busy and self.controller.connected
                                  and self.controller.selected is not None)
        for button in self.operationButtons:
            button.Enable(not self.controller.busy and self.controller.connected
                          and self.controller.selected is not None)

    def onRefresh(self, event):
        self.controller.request("dock_status", callback=self.showResult)

    def onOperation(self, operation):
        self.controller.request("dock_action", operation=operation, callback=self.showOperationResult)

    def showOperationResult(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.feedback.ChangeValue(result["message"])
        if "dock" in result:
            self.showResult(result)
        else:
            self.feedback.SetFocus()

    def showResult(self, result, focus=True):
        if not self or self.IsBeingDeleted():
            return
        data = result["dock"]
        self.report.ChangeValue("Ostatni udany odczyt: " + data["read_at"] + "\n\n" + "\n".join(data["lines"]))
        if focus:
            self.report.SetFocus()

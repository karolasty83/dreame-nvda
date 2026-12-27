"""Read-only cleaning statistics with a single OK button."""
import wx
from gui import guiHelper


class StatisticsDialog(wx.Dialog):
    def __init__(self, parent, data):
        super().__init__(parent, title='Statystyki sprzątania',
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.report = helper.addLabeledControl('Statystyki:', wx.TextCtrl,
            value='Odczyt: ' + data['read_at'] + '\n\n' + '\n'.join(data['lines']),
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(620, 300))
        ok = helper.addItem(wx.Button(self, wx.ID_OK, label='OK'))
        ok.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_OK))
        self.Bind(wx.EVT_CHAR_HOOK, self.onKey)
        self.SetSizerAndFit(sizer)
        self.SetMinSize(self.GetSize())
        wx.CallAfter(self.focusReport)

    def focusReport(self):
        if self and not self.IsBeingDeleted():
            self.report.SetFocus()
            self.report.SetInsertionPoint(0)

    def onKey(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_OK)
        else:
            event.Skip()

"""Native history list, read with arrows; Tab reaches task details."""
import wx
from gui import guiHelper


class HistoryDialog(wx.Dialog):
    def __init__(self, parent, controller, result):
        super().__init__(parent, title='Historia sprzątania', style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.controller = controller
        self.records = []
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.tasks = helper.addLabeledControl('&Historia sprzątania:', wx.ListBox, size=(850, 240))
        self.details = helper.addLabeledControl('&Szczegóły:', wx.TextCtrl,
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(850, 100))
        self.reload = helper.addItem(wx.Button(self, label='&Odśwież listę'))
        self.reload.Bind(wx.EVT_BUTTON, self.onRefresh)
        self.note = helper.addItem(wx.StaticText(self, label=''))
        helper.addItem(wx.Button(self, wx.ID_CANCEL, label='&Zamknij'))
        self.tasks.Bind(wx.EVT_LISTBOX, self.onSelection)
        self.SetSizerAndFit(sizer)
        controller.watch(self.refresh)
        self.setData(result)
        wx.CallAfter(self.tasks.SetFocus)

    def setData(self, result):
        if not self or self.IsBeingDeleted():
            return
        index = self.tasks.GetSelection()
        previous = self.records[index]['timestamp'] if 0 <= index < len(self.records) else None
        self.records = result['history']['records']
        self.tasks.SetItems([record['label'] for record in self.records])
        if self.records:
            selected = next((i for i, record in enumerate(self.records) if record['timestamp'] == previous), 0)
            self.tasks.SetSelection(selected)
        self.onSelection()
        note = ('Najnowsze wpisy jako pierwsze, do 30 wpisów.' if self.records else 'Brak historii sprzątania.')
        note += ' Pomieszczenia oznaczają wybór dla zadania; przy przerwaniu nie wszystkie musiały zostać posprzątane.'
        if result['history'].get('skipped'):
            note += ' Pominięto nieczytelne wpisy.'
        self.note.SetLabel(note)
        self.refresh()
        self.Layout()

    def onSelection(self, event=None):
        index = self.tasks.GetSelection()
        self.details.ChangeValue(self.records[index]['details'] if 0 <= index < len(self.records) else '')

    def refresh(self):
        if not self or self.IsBeingDeleted():
            return
        self.reload.Enable(not self.controller.busy and self.controller.connected and self.controller.selected is not None)

    def onRefresh(self, event):
        if self.reload.IsEnabled():
            self.controller.request('history', callback=self.setData)

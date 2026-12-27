"""Remaining lifetime list; one Tab reaches a separately confirmed reset."""
import wx
from gui import guiHelper


def item_text(item):
    hours = item.get('hours')
    time = f"około {hours:g} godz. pracy" if hours is not None else 'czas pracy: brak odczytu'
    return f"{item['label']} — pozostało {item['remaining']} procent, {time}"


class AccessoriesPanel(wx.Panel):
    def __init__(self, parent, controller, callback):
        super().__init__(parent)
        self.controller = controller
        self.callback = callback
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.choice = helper.addLabeledControl('&Akcesorium i pozostała żywotność:', wx.Choice, choices=[])
        self.resetButton = helper.addItem(wx.Button(self, label='&Zresetuj'))
        self.description = helper.addLabeledControl('Informacja o licznikach:', wx.TextCtrl,
            value='Procent i godziny są odczytywane osobno z robota. Godziny oznaczają pozostały czas pracy, nie czas zegarowy. '
                  'Dla czujników to interwał do czyszczenia. Reset nie czyści fizycznie akcesorium. '
                  'Wykonuje się od razu po potwierdzeniu; nie czeka na Zastosuj ani OK.',
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(620, 90))
        self.resetButton.Bind(wx.EVT_BUTTON, self.onReset)
        self.choice.Bind(wx.EVT_CHOICE, lambda event: self.refresh(self.ready))
        self.SetSizer(sizer)
        self.ready = False
        self.setData({})

    def selected(self):
        index = self.choice.GetSelection()
        return self.items[index] if 0 <= index < len(self.items) else None

    def setData(self, data):
        selected = self.selected()['id'] if hasattr(self, 'items') and self.selected() else None
        self.data = data
        self.items = data.get('items', [])
        self.choice.SetItems([item_text(x) for x in self.items])
        ids = [x['id'] for x in self.items]
        self.choice.SetSelection(ids.index(selected) if selected in ids else 0 if ids else wx.NOT_FOUND)
        self.refresh(self.ready)

    def refresh(self, ready):
        self.ready = ready
        self.choice.Enable(ready and bool(self.items))
        self.resetButton.Enable(ready and self.data.get('reset_available', False) and self.selected() is not None)

    def onReset(self, event):
        if not self.resetButton.IsEnabled() or self.controller.busy:
            return
        item = dict(self.selected())
        with wx.MessageDialog(self,
                f"Czy na pewno chcesz zresetować licznik: {item['label']}?\n"
                f"{item_text(item)}. Po resecie będzie 100 procent.\n"
                'Reset wykonaj po odpowiedniej konserwacji lub wymianie akcesorium. '
                'Ta czynność nie czyści fizycznie akcesorium i działa od razu.',
                'Potwierdzenie resetu akcesorium', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING) as dialog:
            answer = dialog.ShowModal()
        if answer != wx.ID_YES:
            self.resetButton.SetFocus()
            return
        self.controller.request('reset_accessory', item=item['id'], confirmed=True,
                                original=item['remaining'], callback=self.callback)

    def firstControl(self):
        return self.choice if self.choice.IsEnabled() else self.description

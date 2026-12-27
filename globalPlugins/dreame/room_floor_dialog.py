"""Accessible editor for the material and plank direction of one mapped room."""
import wx
from gui import guiHelper

from .backend.room_floor import MATERIALS, READ_ONLY_MATERIALS, DIRECTIONS


class RoomFloorDialog(wx.Dialog):
    def __init__(self, parent, controller, result):
        super().__init__(parent, title='Właściwości podłogi — ' + result['room_floor']['name'],
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.controller = controller
        self.data = {}
        self.materialCodes = []
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.material = helper.addLabeledControl('&Rodzaj podłogi:', wx.Choice)
        self.direction = helper.addLabeledControl('&Kierunek desek lub paneli względem mapy:', wx.Choice,
                                                  choices=list(DIRECTIONS.values()))
        self.explanation = helper.addLabeledControl('Opis ustawień:', wx.TextCtrl,
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(580, 120))
        self.feedback = helper.addLabeledControl('Ostatni komunikat:', wx.TextCtrl, style=wx.TE_READONLY)
        self.reload = helper.addItem(wx.Button(self, label='&Odczytaj ponownie'))
        buttons = wx.StdDialogButtonSizer()
        self.save = wx.Button(self, wx.ID_OK, label='&Zapisz')
        self.cancel = wx.Button(self, wx.ID_CANCEL, label='Anuluj')
        buttons.AddButton(self.save)
        buttons.AddButton(self.cancel)
        buttons.Realize()
        helper.addItem(buttons)
        self.material.Bind(wx.EVT_CHOICE, self.onMaterial)
        self.direction.Bind(wx.EVT_CHOICE, lambda event: self.refresh())
        self.reload.Bind(wx.EVT_BUTTON, self.onReload)
        self.save.Bind(wx.EVT_BUTTON, self.onSave)
        self.Bind(wx.EVT_CLOSE, self.onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self.onKey)
        self.SetSizerAndFit(sizer)
        self.setData(result)
        controller.watch(self.refresh)
        wx.CallAfter((self.material if self.material.IsEnabled() else self.explanation).SetFocus)

    def selectedMaterial(self):
        index = self.material.GetSelection()
        return self.materialCodes[index] if 0 <= index < len(self.materialCodes) else None

    def setData(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.data = result['room_floor']
        material = self.data['material']
        options = list(MATERIALS.items())
        if material not in MATERIALS:
            options.insert(0, (material, READ_ONLY_MATERIALS.get(material, 'Nie odczytano rodzaju podłogi')))
        self.materialCodes = [code for code, label in options]
        self.material.SetItems([label for code, label in options])
        self.material.SetSelection(self.materialCodes.index(material))
        self.direction.SetSelection(list(DIRECTIONS).index(self.data['direction'])
                                    if self.data['direction'] in DIRECTIONS else wx.NOT_FOUND)
        label = MATERIALS.get(material, READ_ONLY_MATERIALS.get(material, 'Nie odczytano'))
        direction = DIRECTIONS.get(self.data['direction'], 'Nie dotyczy lub brak odczytu')
        self.explanation.ChangeValue('Odczytany rodzaj podłogi: ' + label + '.\n'
                                     'Odczytany kierunek: ' + direction + '.\n\n' + self.data['note'])
        self.refresh()

    def onMaterial(self, event):
        if self.selectedMaterial() == 1 and self.direction.GetSelection() == wx.NOT_FOUND:
            self.direction.SetSelection(0)
        self.refresh()

    def refresh(self):
        if not self or self.IsBeingDeleted():
            return
        ready = not self.controller.busy and self.controller.connected and self.controller.selected is not None
        editable = ready and self.data.get('editable', False)
        wood = self.selectedMaterial() == 1
        self.material.Enable(editable)
        self.direction.Enable(editable and wood and self.data.get('direction_supported', False))
        self.reload.Enable(ready)
        valid = self.selectedMaterial() in MATERIALS
        if wood and self.data.get('direction_supported'):
            valid = valid and self.direction.GetSelection() != wx.NOT_FOUND
        self.save.Enable(editable and valid)
        self.cancel.Enable(not self.controller.busy)
        self.feedback.ChangeValue(self.controller.message)

    def onReload(self, event):
        if self.reload.IsEnabled():
            self.controller.request('room_floor', identifier=self.data['id'], map_id=self.data['map_id'],
                                    callback=self.showReloaded)

    def showReloaded(self, result):
        self.setData(result)
        if self and not self.IsBeingDeleted():
            (self.material if self.material.IsEnabled() else self.explanation).SetFocus()

    def onSave(self, event):
        if not self.save.IsEnabled():
            return
        direction = None
        if self.direction.IsEnabled():
            direction = list(DIRECTIONS)[self.direction.GetSelection()]
        self.controller.request('save_room_floor', identifier=self.data['id'], material=self.selectedMaterial(),
                                direction=direction, original=self.data, callback=self.saved)

    def saved(self, result):
        if self and not self.IsBeingDeleted():
            self.EndModal(wx.ID_OK)

    def onClose(self, event):
        if self.controller.busy:
            event.Veto()
        else:
            self.EndModal(wx.ID_CANCEL)

    def onKey(self, event):
        if self.controller.busy and event.GetKeyCode() == wx.WXK_ESCAPE:
            return
        event.Skip()

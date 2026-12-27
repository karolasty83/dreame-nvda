"""Keyboard-accessible room list and room-name editor for the active map."""
import wx
from gui import guiHelper


class MapsDialog(wx.Dialog):
    def __init__(self, parent, controller, result):
        super().__init__(parent, title='Mapy — pomieszczenia', style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.controller = controller
        self.data = {'rooms': []}
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.rooms = helper.addLabeledControl('&Pomieszczenia aktywnej mapy:', wx.ListBox, size=(550, 240))
        self.rename = helper.addItem(wx.Button(self, label='&Zmień nazwę… (F2)'))
        self.rename.Bind(wx.EVT_BUTTON, self.onRename)
        self.floor = helper.addItem(wx.Button(self, label='Właściwości &podłogi…'))
        self.floor.Bind(wx.EVT_BUTTON, self.onFloor)
        self.reload = helper.addItem(wx.Button(self, label='&Odśwież listę'))
        self.reload.Bind(wx.EVT_BUTTON, self.onRefresh)
        self.feedback = helper.addLabeledControl('Ostatni komunikat:', wx.TextCtrl, style=wx.TE_READONLY)
        helper.addItem(wx.Button(self, wx.ID_CANCEL, label='Zam&knij'))
        self.Bind(wx.EVT_CHAR_HOOK, self.onKey)
        self.rooms.Bind(wx.EVT_LISTBOX, self.refresh)
        self.SetSizerAndFit(sizer)
        controller.watch(self.refresh)
        self.setData(result)
        wx.CallAfter(self.rooms.SetFocus)

    def selectedRoom(self):
        index = self.rooms.GetSelection()
        return self.data['rooms'][index] if 0 <= index < len(self.data['rooms']) else None

    def setData(self, result):
        if not self or self.IsBeingDeleted():
            return
        previous = self.selectedRoom()
        old_map = self.data.get('map_id')
        self.data = result['maps']
        self.rooms.SetItems([room['name'] + ', ' + room.get('floor_description', 'rodzaj podłogi: nie określono')
                             for room in self.data['rooms']])
        if self.data['rooms']:
            selected = next((i for i, room in enumerate(self.data['rooms'])
                if old_map == self.data['map_id'] and previous and room['id'] == previous['id']), 0)
            self.rooms.SetSelection(selected)
        self.refresh()

    def refresh(self, event=None):
        if not self or self.IsBeingDeleted():
            return
        idle = not self.controller.busy and self.controller.connected and self.controller.selected is not None
        self.rename.Enable(idle and self.selectedRoom() is not None)
        self.floor.Enable(idle and self.selectedRoom() is not None)
        self.reload.Enable(idle)
        self.feedback.ChangeValue(self.controller.message)

    def onRefresh(self, event):
        if self.reload.IsEnabled():
            self.controller.request('maps', callback=self.setData)

    def onKey(self, event):
        if event.GetKeyCode() == wx.WXK_F2 and event.GetModifiers() == wx.MOD_NONE:
            self.onRename(event)
        else:
            event.Skip()

    def onRename(self, event):
        room = self.selectedRoom()
        if not self.rename.IsEnabled() or not room:
            return
        with wx.TextEntryDialog(self, 'Nazwa pomieszczenia:', 'Zmień nazwę', room['name']) as editor:
            if editor.ShowModal() != wx.ID_OK:
                return
            name = editor.GetValue().strip()
        if not name:
            wx.MessageBox('Wpisz nazwę pomieszczenia.', 'Zmień nazwę', wx.OK | wx.ICON_WARNING, self)
            return
        if name == room['name']:
            self.rooms.SetFocus()
            return
        self.controller.request('rename_room', identifier=room['id'], name=name,
                                original=self.data, callback=self.showRenamed)

    def onFloor(self, event):
        room = self.selectedRoom()
        if not self.floor.IsEnabled() or room is None:
            return
        self.controller.request('room_floor', identifier=room['id'], map_id=self.data['map_id'],
                                callback=self.showFloor)

    def showFloor(self, result):
        if not self or self.IsBeingDeleted():
            return
        from .room_floor_dialog import RoomFloorDialog
        with RoomFloorDialog(self, self.controller, result) as dialog:
            saved = dialog.ShowModal() == wx.ID_OK
        if self and not self.IsBeingDeleted():
            if saved:
                self.onRefresh(None)
            self.rooms.SetFocus()

    def showRenamed(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.setData(result)
        self.rooms.SetFocus()

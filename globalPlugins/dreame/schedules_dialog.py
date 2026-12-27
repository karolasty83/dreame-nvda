"""Native, keyboard-accessible robot schedules; saving never starts cleaning."""
import wx
from gui import guiHelper
from .backend.schedules import MODES, SUCTION, ROUTES, DAYS, L10S_ROUTES
from .moisture_control import MoistureControl


class ScheduleEditor(wx.Dialog):
    def __init__(self, parent, options):
        super().__init__(parent, title='Edytuj zadanie' if options.get('plan') else 'Dodaj zadanie',
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.options = options
        self.legacyL10s = options.get('legacy_l10s', False)
        self.routeNames = L10S_ROUTES if self.legacyL10s else ROUTES
        self.roomOrder = []
        self.roomNames = {r['id']: r['name'] for r in options.get('rooms', [])}
        self.checkboxes = {}
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        helper.addItem(wx.StaticText(self, label='Czas według strefy robota. Zapis nie uruchamia sprzątania.'))
        self.hour = helper.addLabeledControl('&Godzina:', wx.Choice, choices=[f'{value:02d}' for value in range(24)])
        self.hour.SetSelection(0)
        self.minute = helper.addLabeledControl('&Minuta:', wx.Choice, choices=[f'{value:02d}' for value in range(60)])
        self.minute.SetSelection(0)
        self.enabled = helper.addItem(wx.CheckBox(self, label='Zadanie &włączone'))
        self.enabled.SetValue(True)
        self.repeat = helper.addLabeledControl('&Powtarzanie:', wx.Choice, choices=['Jednorazowo', 'Co tydzień w wybrane dni'])
        self.repeat.SetSelection(0)
        self.days = {}
        daySizer = wx.BoxSizer(wx.HORIZONTAL)
        for index in [1, 2, 3, 4, 5, 6, 0]:
            box = wx.CheckBox(self, label=DAYS[index].capitalize())
            daySizer.Add(box, 0, wx.RIGHT, 8)
            self.days[index] = box
        sizer.Add(daySizer, 0, wx.ALL, 5)
        self.profile = helper.addLabeledControl('&Profil sprzątania:', wx.Choice,
            choices=['Niestandardowe'] + (['CleanGenius'] if options.get('genius_supported') else []))
        self.profile.SetSelection(0)
        self.scope = helper.addLabeledControl('&Obszar:', wx.Choice,
            choices=['Cały dom'] + (['Wybrane pomieszczenia'] if options.get('rooms') and options.get('map_id') else []))
        self.scope.SetSelection(0)
        self.roomsPanel = wx.ScrolledWindow(self, style=wx.TAB_TRAVERSAL, size=(550, 110))
        self.roomsPanel.SetScrollRate(0, 15)
        roomSizer = wx.BoxSizer(wx.VERTICAL)
        for room in options.get('rooms', []):
            identifier = room['id']
            box = wx.CheckBox(self.roomsPanel, label=room['name'])
            box.Bind(wx.EVT_CHECKBOX, lambda event, r=identifier: self.toggleRoom(r, event.IsChecked()))
            roomSizer.Add(box, 0, wx.ALL, 3)
            self.checkboxes[identifier] = box
        self.roomsPanel.SetSizer(roomSizer)
        self.roomsPanel.FitInside()
        helper.addItem(self.roomsPanel)
        self.modeCodes = [0, 1, 2] if self.legacyL10s else list(MODES)
        self.mode = helper.addLabeledControl('&Rodzaj sprzątania:', wx.Choice, choices=[MODES[code] for code in self.modeCodes])
        self.mode.SetSelection(2)
        self.intensity = helper.addLabeledControl('&Dokładność CleanGenius:', wx.Choice,
            choices=['Sprzątanie rutynowe', 'Sprzątanie dokładne'])
        self.intensity.SetSelection(0)
        self.suction = helper.addLabeledControl('&Siła ssania:', wx.Choice, choices=SUCTION)
        self.suction.SetSelection(1)
        self.waterLevel = None
        if self.legacyL10s:
            self.water = None
            self.waterLevel = helper.addLabeledControl('&Nawilżenie mopów:', wx.Choice,
                                                       choices=['Niskie', 'Średnie', 'Wysokie'])
            self.waterLevel.SetSelection(1)
        else:
            self.water = MoistureControl(self, helper, 16)
        self.cycles = helper.addLabeledControl('&Liczba cykli:', wx.Choice, choices=['1', '2', '3'])
        self.cycles.SetSelection(0)
        self.route = helper.addLabeledControl('Rodzaj &przejazdu:', wx.Choice, choices=list(self.routeNames.values()))
        self.routeCodes = list(self.routeNames)
        self.route.SetSelection(0)
        self.parametersNote = helper.addItem(wx.StaticText(self, label=''))
        buttons = wx.StdDialogButtonSizer()
        save = wx.Button(self, wx.ID_OK, label='&Zapisz zadanie')
        cancel = wx.Button(self, wx.ID_CANCEL, label='&Anuluj')
        buttons.AddButton(save)
        buttons.AddButton(cancel)
        buttons.Realize()
        sizer.Add(buttons, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        self.profile.Bind(wx.EVT_CHOICE, self.update)
        self.repeat.Bind(wx.EVT_CHOICE, self.update)
        self.scope.Bind(wx.EVT_CHOICE, self.update)
        self.mode.Bind(wx.EVT_CHOICE, self.update)
        save.Bind(wx.EVT_BUTTON, self.onSave)
        self.SetSizerAndFit(sizer)
        if options.get('plan'):
            self.loadPlan(options['plan'])
        self.update()
        wx.CallAfter(self.hour.SetFocus)

    def loadPlan(self, plan):
        hour, minute = map(int, plan['time'].split(':'))
        self.hour.SetSelection(hour)
        self.minute.SetSelection(minute)
        self.enabled.SetValue(plan['enabled'])
        self.repeat.SetSelection(0 if plan['once'] else 1)
        for index, box in self.days.items():
            box.SetValue(plan['days'][index] == '1')
        genius = plan.get('profile') == 'genius'
        self.profile.SetSelection(1 if genius else 0)
        self.scope.SetSelection(1 if plan['scope'] == 'rooms' else 0)
        self.mode.SetSelection(self.modeCodes.index(plan['mode']))
        self.update()
        if genius:
            self.intensity.SetSelection(plan['intensity'] - 1)
        else:
            self.suction.SetSelection(plan['suction'])
            self.cycles.SetSelection(plan['cycles'] - 1)
            if self.waterLevel is not None:
                self.waterLevel.SetSelection(plan['water'] - 1)
            else:
                self.water.slider.SetValue(plan['water'])
                self.water.update()
            self.route.SetSelection(self.routeCodes.index(plan['route']))
        for identifier in plan.get('rooms', []):
            self.checkboxes[identifier].SetValue(True)
            self.toggleRoom(identifier, True)

    def toggleRoom(self, identifier, checked):
        if identifier in self.roomOrder:
            self.roomOrder.remove(identifier)
        if checked:
            self.roomOrder.append(identifier)
        for room, box in self.checkboxes.items():
            prefix = str(self.roomOrder.index(room) + 1) + '. ' if room in self.roomOrder else ''
            box.SetLabel(prefix + self.roomNames[room])

    def update(self, event=None):
        rooms = self.scope.GetSelection() == 1
        genius = self.profile.GetSelection() == 1
        oldMode = self.modeCodes[self.mode.GetSelection()]
        codes = [0, 1, 2] if self.legacyL10s else [2, 3] if genius else list(MODES)[:3 if rooms else 4]
        if self.modeCodes != codes:
            self.mode.SetItems([MODES[code] for code in codes])
            self.mode.SetSelection(codes.index(oldMode) if oldMode in codes else codes.index(2))
            self.modeCodes = codes
        mode = self.modeCodes[self.mode.GetSelection()]
        self.intensity.Enable(genius)
        self.cycles.Enable(not genius)
        self.parametersNote.SetLabel('CleanGenius sam dobierze ssanie, nawilżenie, liczbę cykli i przejazd.' if genius else
            'Dla wybranych pomieszczeń parametry są wspólne. Kolejność: według zaznaczenia pomieszczeń.')
        for box in self.days.values():
            box.Enable(self.repeat.GetSelection() == 1)
        self.roomsPanel.Show(rooms)
        previousRoute = self.routeCodes[self.route.GetSelection()]
        self.routeCodes = ([1] if mode == 0 else [1, 2]) if self.legacyL10s else [1, 4] if mode in (0, 2) else [1, 2, 3, 4]
        self.route.SetItems([self.routeNames[code] for code in self.routeCodes])
        self.route.SetSelection(self.routeCodes.index(previousRoute) if previousRoute in self.routeCodes else 0)
        self.route.Enable(not rooms and not genius and not (self.legacyL10s and mode == 0))
        if self.waterLevel is not None:
            self.waterLevel.Enable(mode != 0)
        else:
            self.water.enable(not genius and mode != 0)
        self.suction.Enable(not genius and mode != 1)
        self.Layout()

    def plan(self):
        rooms = self.scope.GetSelection() == 1
        plan = dict(time=f"{self.hour.GetStringSelection()}:{self.minute.GetStringSelection()}", enabled=self.enabled.GetValue(),
                    once=self.repeat.GetSelection() == 0,
                    days=''.join('1' if self.days[i].GetValue() else '0' for i in range(7)),
                    scope='rooms' if rooms else 'all', mode=self.modeCodes[self.mode.GetSelection()],
                    suction=self.suction.GetSelection(), water=self.waterLevel.GetSelection() + 1 if self.waterLevel is not None else self.water.value(),
                    cycles=self.cycles.GetSelection() + 1, route=self.routeCodes[self.route.GetSelection()])
        if self.profile.GetSelection() == 1:
            for key in ('suction', 'water', 'cycles', 'route'):
                del plan[key]
            plan.update(profile='genius', intensity=self.intensity.GetSelection() + 1)
        else:
            plan['profile'] = 'custom'
        if rooms:
            plan.update(rooms=list(self.roomOrder), map_id=self.options['map_id'])
        return plan

    def onSave(self, event):
        from .backend.schedules import encode
        try:
            encode(1, self.plan(), self.options.get('model'))
        except RuntimeError as error:
            wx.MessageBox(str(error), 'Ustawienia zadania', wx.OK | wx.ICON_WARNING, self)
            return
        self.EndModal(wx.ID_OK)


class SchedulesDialog(wx.Dialog):
    def __init__(self, parent, controller, result):
        super().__init__(parent, title='Harmonogram zadań', style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.controller = controller
        sizer = wx.BoxSizer(wx.VERTICAL)
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.tasks = helper.addLabeledControl('&Zadania:', wx.ListBox, size=(780, 220))
        self.tasks.Bind(wx.EVT_KEY_DOWN, self.onKey)
        self.enabled = helper.addItem(wx.CheckBox(self, label='Zadanie &włączone'))
        self.enabled.Bind(wx.EVT_CHECKBOX, self.onToggle)
        self.edit = helper.addItem(wx.Button(self, label='&Edytuj zadanie…'))
        self.edit.Bind(wx.EVT_BUTTON, self.onEdit)
        self.remove = helper.addItem(wx.Button(self, label='&Usuń zadanie…'))
        self.remove.Bind(wx.EVT_BUTTON, self.onDelete)
        self.add = helper.addItem(wx.Button(self, label='&Dodaj zadanie…'))
        self.add.Bind(wx.EVT_BUTTON, self.onAdd)
        self.reload = helper.addItem(wx.Button(self, label='&Odśwież listę'))
        self.reload.Bind(wx.EVT_BUTTON, self.onRefresh)
        self.feedback = helper.addLabeledControl('Ostatni komunikat:', wx.TextCtrl, style=wx.TE_READONLY)
        self.note = helper.addItem(wx.StaticText(self, label=''))
        helper.addItem(wx.Button(self, wx.ID_CANCEL, label='&Zamknij'))
        self.SetSizerAndFit(sizer)
        self.tasks.Bind(wx.EVT_LISTBOX, self.refresh)
        controller.watch(self.refresh)
        self.setData(result)
        wx.CallAfter(self.tasks.SetFocus)

    def refresh(self, event=None):
        if not self or self.IsBeingDeleted():
            return
        idle = not self.controller.busy and self.controller.connected and self.controller.selected is not None
        task = self.selectedTask()
        self.enabled.SetValue(bool(task and task.get('status') in ('1', '2')))
        self.enabled.Enable(idle and self.data['editable'] and bool(task and task.get('status') in ('0', '1', '2')))
        self.add.Enable(idle and self.data['editable'])
        self.edit.Enable(idle and self.data['editable'] and bool(task and task.get('status') in ('0', '1', '2')))
        self.remove.Enable(idle and self.data['editable'] and self.tasks.GetSelection() != wx.NOT_FOUND)
        self.reload.Enable(idle)
        self.feedback.ChangeValue(self.controller.message)

    def setData(self, result):
        if not self or self.IsBeingDeleted():
            return
        previous = self.tasks.GetSelection()
        previousTask = self.selectedTask() if hasattr(self, 'data') else None
        self.data = result['schedules']
        self.tasks.SetItems([task['label'] for task in self.data['tasks']])
        if self.data['tasks']:
            selected = next((index for index, task in enumerate(self.data['tasks'])
                             if previousTask and task['id'] == previousTask['id']),
                            min(max(0, previous), len(self.data['tasks']) - 1))
            self.tasks.SetSelection(selected)
        self.note.SetLabel(('Brak zadań. ' if not self.data['tasks'] else '') +
                           'Strefa czasu: ' + self.data['timezone'] +
                           ('.' if self.data['editable'] else '. Dostępny tylko odczyt harmonogramu.'))
        self.refresh()
        self.Layout()

    def selectedTask(self):
        index = self.tasks.GetSelection()
        return self.data['tasks'][index] if 0 <= index < len(self.data['tasks']) else None

    def onToggle(self, event):
        wanted = self.enabled.GetValue()
        task = self.selectedTask()
        # Keep the last confirmed state while the network worker is running.
        self.refresh()
        if (self.controller.busy or not self.controller.connected or self.controller.selected is None
                or not self.data['editable'] or not task or task.get('status') not in ('0', '1', '2')):
            return
        self.controller.request('set_schedule_enabled', identifier=task['id'], enabled=wanted,
                                original=self.data['raw'],
                                callback=lambda result, target=task['id']: self.showToggled(result, target))

    def showToggled(self, result, target):
        if not self or self.IsBeingDeleted():
            return
        self.setData(result)
        selected = self.selectedTask()
        if selected and selected['id'] == target and self.enabled.IsEnabled():
            self.enabled.SetFocus()

    def onRefresh(self, event):
        self.controller.request('schedules', callback=self.setData)

    def onAdd(self, event):
        self.controller.request('schedule_options', callback=self.showEditor)

    def onEdit(self, event):
        task = self.selectedTask()
        if (self.controller.busy or not self.controller.connected or self.controller.selected is None
                or not self.data['editable'] or not task or task.get('status') not in ('0', '1', '2')):
            return
        original, identifier = self.data['raw'], task['id']
        self.controller.request('schedule_edit_options', identifier=identifier, original=original,
            callback=lambda result: self.showEditEditor(result, identifier, original))

    def showEditEditor(self, result, identifier, original):
        if not self or self.IsBeingDeleted() or not self.IsShown():
            return
        with ScheduleEditor(self, result['schedule_options']) as editor:
            if editor.ShowModal() == wx.ID_OK:
                self.controller.request('update_schedule', identifier=identifier, plan=editor.plan(),
                                        original=original, callback=self.showEdited)
        self.tasks.SetFocus()

    def showEdited(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.setData(result)
        self.tasks.SetFocus()

    def showEditor(self, result):
        if not self or self.IsBeingDeleted() or not self.IsShown():
            return
        with ScheduleEditor(self, result['schedule_options']) as editor:
            if editor.ShowModal() == wx.ID_OK:
                self.controller.request('create_schedule', plan=editor.plan(), original=self.data['raw'], callback=self.showCreated)
        self.tasks.SetFocus()

    def showCreated(self, result):
        if not self or self.IsBeingDeleted():
            return
        previous = {task['id'] for task in self.data['tasks']}
        self.setData(result)
        for index, task in enumerate(self.data['tasks']):
            if task['id'] not in previous:
                self.tasks.SetSelection(index)
                break
        self.refresh()
        self.tasks.SetFocus()

    def showDeleted(self, result):
        if not self or self.IsBeingDeleted():
            return
        self.setData(result)
        self.tasks.SetFocus()

    def onKey(self, event):
        if event.GetKeyCode() == wx.WXK_DELETE:
            self.onDelete(event)
        elif event.GetKeyCode() == wx.WXK_F2:
            self.onEdit(event)
        else:
            event.Skip()

    def onDelete(self, event):
        index = self.tasks.GetSelection()
        if self.controller.busy or not self.data['editable'] or index == wx.NOT_FOUND:
            return
        task = self.data['tasks'][index]
        if wx.MessageBox('Czy na pewno usunąć zadanie?\n' + task['label'], 'Usuń zadanie',
                         wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            return
        self.controller.request('delete_schedule', identifier=task['id'], confirmed=True,
                                original=self.data['raw'], callback=self.showDeleted)

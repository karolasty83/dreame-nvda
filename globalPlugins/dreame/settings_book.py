"""Category page container that never moves focus when showing a page."""
import wx


class SettingsBook(wx.Panel):
    def __init__(self, parent):
        super().__init__(parent)
        self.pages = []
        self.selection = wx.NOT_FOUND
        self.sizer = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(self.sizer)

    def AddPage(self, page, title):
        self.pages.append(page)
        self.sizer.Add(page, 1, wx.EXPAND)
        page.Show(len(self.pages) == 1)
        if self.selection == wx.NOT_FOUND:
            self.selection = 0
        # Reserve room for the largest category without stacking hidden pages.
        sizes = [entry.GetBestSize() for entry in self.pages]
        self.SetMinSize((max(size.width for size in sizes), max(size.height for size in sizes)))

    def GetSelection(self):
        return self.selection

    def SetSelection(self, index):
        if not 0 <= index < len(self.pages):
            raise IndexError('Invalid settings category page')
        previous = self.selection
        if index != previous:
            if previous != wx.NOT_FOUND:
                self.pages[previous].Hide()
            # wx.Simplebook explicitly calls SetFocus here. Show alone leaves
            # focus on the category list; Tab enters the selected category.
            self.pages[index].Show()
            self.selection = index
            self.Layout()
        return previous

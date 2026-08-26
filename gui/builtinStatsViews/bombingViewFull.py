# =============================================================================
# Copyright (C) 2010 Diego Duclos
#
# This file is part of pyfa.
#
# pyfa is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# pyfa is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with pyfa.  If not, see <http://www.gnu.org/licenses/>.
# =============================================================================

# noinspection PyPackageRequirements
import wx

import gui.mainFrame
from gui.bitmap_loader import BitmapLoader
from gui.statsView import StatsView
from service.bombing import getBombingStats, getBombInfo

_t = wx.GetTranslation


class BombingViewFull(StatsView):
    name = "bombingViewFull"

    def __init__(self, parent):
        StatsView.__init__(self)
        self.parent = parent
        self._cachedValues = []
        self.mainFrame = gui.mainFrame.MainFrame.getInstance()

    def getHeaderText(self, fit):
        return _t("Bombing")

    def getTextExtentW(self, text):
        width, height = self.parent.GetTextExtent(text)
        return width

    def populatePanel(self, contentPanel, headerPanel):
        contentSizer = contentPanel.GetSizer()
        self.panel = contentPanel

        self.headerPanel = headerPanel

        # Display table
        sizerBombing = wx.FlexGridSizer(7, 5, 0, 0)
        for i in range(4):
            sizerBombing.AddGrowableCol(i + 1)
        contentSizer.Add(sizerBombing, 0, wx.EXPAND, 0)

        # first row is for icons
        bitmap = BitmapLoader.getStaticBitmap("skill_big", contentPanel, "gui")
        tooltip = wx.ToolTip(_t("Covert Ops level"))
        bitmap.SetToolTip(tooltip)
        sizerBombing.Add(bitmap, 0, wx.ALIGN_CENTER)
        toolTipText = {
            "em": _t("Electron Bomb"),
            "thermal": _t("Scorch Bomb"),
            "kinetic": _t("Concussion Bomb"),
            "explosive": _t("Shrapnel Bomb")
        }
        for damageType in ("em", "thermal", "kinetic", "explosive"):
            bitmap = BitmapLoader.getStaticBitmap("%s_big" % damageType, contentPanel, "gui")
            tooltip = wx.ToolTip(toolTipText[damageType])
            bitmap.SetToolTip(tooltip)
            sizerBombing.Add(bitmap, 0, wx.ALIGN_CENTER)

        # the other rows are for each possible level of Covert Ops skill
        for covertLevel in ("0", "1", "2", "3", "4", "5"):
            label = wx.StaticText(contentPanel, wx.ID_ANY, "%s" % covertLevel)
            tooltip = wx.ToolTip(_t("Covert Ops level"))
            label.SetToolTip(tooltip)
            sizerBombing.Add(label, 0, wx.ALIGN_CENTER)

            for damageType in ("em", "thermal", "kinetic", "explosive"):
                label = wx.StaticText(contentPanel, wx.ID_ANY, "0.0")
                setattr(self, "labelDamagetypeCovertlevel%s%s" % (damageType.capitalize(), covertLevel), label)
                sizerBombing.Add(label, 0, wx.ALIGN_CENTER)

    def refreshPanel(self, fit):
        # If we did anything interesting, we'd update our labels to reflect the new fit's stats here
        if fit is None:
            return

        stats = getBombingStats(fit)
        bombInfo = {damageType: getBombInfo(damageType)
                    for damageType in ("em", "thermal", "kinetic", "explosive")}
        for covertLevel in ("0", "1", "2", "3", "4", "5"):
            for damageType in ("em", "thermal", "kinetic", "explosive"):
                bomb, bomber = bombInfo[damageType]
                label = getattr(self, "labelDamagetypeCovertlevel%s%s" % (damageType.capitalize(), covertLevel))
                label.SetLabel("{:.1f}".format(stats[(damageType, int(covertLevel))]))
                if covertLevel != "0":
                    label.SetToolTip("Number of %s to kill a %s using a %s "
                                 "with Covert Ops level %s" % (bomb.customName, fit.name, bomber, covertLevel))
                else:
                    label.SetToolTip("Number of %s to kill a %s with Covert Ops level %s" %
                                     (bomb.customName, fit.name, covertLevel))


        self.panel.Layout()
        self.headerPanel.Layout()


BombingViewFull.register()

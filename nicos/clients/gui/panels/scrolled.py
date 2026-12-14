# *****************************************************************************
# NICOS, the Networked Instrument Control System of the MLZ
# Copyright (c) 2009-2024 by the NICOS contributors (see AUTHORS)
#
# This program is free software; you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free Software
# Foundation; either version 2 of the License, or (at your option) any later
# version.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE.  See the GNU General Public License for more
# details.
#
# You should have received a copy of the GNU General Public License along with
# this program; if not, write to the Free Software Foundation, Inc.,
# 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Module authors:
#   Matt Clarke <matt.clarke@ess.eu>
#
# *****************************************************************************

from nicos.clients.gui.panels.base import SetupDepPanelMixin
from nicos.guisupport.qt import (
    QGridLayout,
    QHBoxLayout,
    QLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from nicos.utils.loggers import NicosLogger


class Scrolled(QWidget, SetupDepPanelMixin):
    setWidgetVisible = SetupDepPanelMixin.setWidgetVisible
    layout_type = QLayout
    logger_name = "Scrolled"

    def __init__(self, item, window, menuwindow, topwindow, parent=None):
        from nicos.clients.gui.panels.utils import createWindowItem

        QWidget.__init__(self, parent)
        self.log = NicosLogger(self.logger_name)
        self.log.parent = topwindow.log
        SetupDepPanelMixin.__init__(self, window.client, item.options)

        container = QWidget(self)
        scroll = QScrollArea()
        scroll.setWidget(container)
        scroll.setWidgetResizable(True)
        layout = QGridLayout(parent)
        layout.addWidget(scroll)
        sub_layout = QGridLayout(container)
        sub_layout.setContentsMargins(0, 0, 0, 0)

        if len(item.children) > 1:
            self.log.error(
                "Scrolled can only contain one subitem, ignoring other items"
            )

        if item.children:
            sub = createWindowItem(
                item.children[0], window, menuwindow, topwindow, self.log
            )
            if sub:
                sub_layout.addWidget(sub)

        self.setLayout(layout)

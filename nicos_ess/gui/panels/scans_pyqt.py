"""NICOS GUI scan plot window."""

from nicos.clients.gui.panels.plot import PlotPanel
from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMenu,
    Qt,
    QToolBar,
    QToolButton,
    QWidgetAction,
)
from nicos.utils import findResource
from nicos_ess.gui.utils import get_icon


class ScansPanelTesting(PlotPanel):
    """Provides a display for the scans of the current experiment.

    The toolbar buttons are only placed so far. Each one is disabled until its
    function is implemented.
    """

    panelName = "Scans (testing)"

    def __init__(self, parent, client, options):
        PlotPanel.__init__(self, parent, client, options)
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/scans.ui"))

        self.x_menu = QMenu(self)
        self.actionXAxis = self.x_menu.menuAction()
        self.actionXAxis.setText("&X axis")

        self.y_menu = QMenu(self)
        self.actionYAxis = self.y_menu.menuAction()
        self.actionYAxis.setText("&Y axis")

        self.norm_menu = QMenu(self)
        self.actionNormalized = self.norm_menu.menuAction()
        self.actionNormalized.setText("&Normalized")
        self.actionNormalized.setCheckable(True)

        self.splitter.setSizes([20, 80])

        self.bars = [self.create_plot_toolbar(), self.create_fit_toolbar()]
        for index, bar in enumerate(self.bars):
            self.layout().insertWidget(index, bar)
            for action in bar.actions():
                action.setEnabled(False)
        self.set_icons()

    def set_icons(self):
        self.actionPrint.setIcon(get_icon("print-24px.svg"))
        self.actionSavePlot.setIcon(get_icon("save-24px.svg"))
        self.actionUnzoom.setIcon(get_icon("reset_zoom-24px.svg"))

    def create_plot_toolbar(self):
        bar = QToolBar("Scans (testing)")
        bar.addAction(self.actionSavePlot)
        self.show_tool_text(bar, self.actionSavePlot)
        bar.addAction(self.actionPrint)
        self.show_tool_text(bar, self.actionPrint)
        bar.addSeparator()
        bar.addAction(self.actionXAxis)
        bar.addAction(self.actionYAxis)
        bar.addAction(self.actionNormalized)
        bar.addSeparator()
        bar.addAction(self.actionLogXScale)
        bar.addAction(self.actionLogScale)
        bar.addAction(self.actionUnzoom)
        self.show_tool_text(bar, self.actionUnzoom)
        bar.addSeparator()
        bar.addAction(self.actionAutoScale)
        bar.addAction(self.actionScaleX)
        bar.addAction(self.actionScaleY)
        bar.addAction(self.actionLegend)
        bar.addAction(self.actionErrors)
        bar.addAction(self.actionResetPlot)
        bar.addAction(self.actionDeletePlot)
        bar.addSeparator()
        bar.addAction(self.actionAutoDisplay)
        bar.addAction(self.actionCombine)
        return bar

    def create_fit_toolbar(self):
        bar = QToolBar("Scan fitting (testing)")
        bar.addAction(self.actionFitPeak)

        self.fitPickCheckbox = QCheckBox("Pick", bar)
        frame = QFrame(bar)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.addWidget(self.fitPickCheckbox)
        pick_action = QWidgetAction(bar)
        pick_action.setDefaultWidget(frame)
        bar.addAction(pick_action)

        self.fitComboBox = QComboBox(bar)
        for action in (
            self.actionFitPeakGaussian,
            self.actionFitPeakLorentzian,
            self.actionFitPeakPV,
            self.actionFitPeakPVII,
            self.actionFitTc,
            self.actionFitCosine,
            self.actionFitSigmoid,
            self.actionFitLinear,
            self.actionFitExponential,
        ):
            self.fitComboBox.addItem(action.text().replace("&", ""))
        combo_action = QWidgetAction(bar)
        combo_action.setDefaultWidget(self.fitComboBox)
        bar.addAction(combo_action)

        bar.addSeparator()
        bar.addAction(self.actionFitArby)
        return bar

    def show_tool_text(self, toolbar, action):
        widget = toolbar.widgetForAction(action)
        if isinstance(widget, QToolButton):
            widget.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

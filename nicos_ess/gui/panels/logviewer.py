"""NICOS GUI log viewer panel with simple filter options."""

import html
import os.path

from nicos.clients.gui.panels import Panel
from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import QDateTime, pyqtSlot
from nicos.utils import findResource


class LogViewerPanel(Panel):
    """Provides a possibility to view various NICOS log files."""

    panelName = "Log viewer"

    def __init__(self, parent, client, options):
        Panel.__init__(self, parent, client, options)

        self._logPath = "log"

        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/logviewer.ui"))

        # initialize date/time range to display logs from yesterday
        # (same time) to now
        self.dateTimeEditFrom.setDateTime(QDateTime.currentDateTime().addDays(-1))
        self.dateTimeEditTo.setDateTime(QDateTime.currentDateTime())

        client.connected.connect(self.on_client_connected)
        client.disconnected.connect(self.on_client_disconnected)

    def on_client_disconnected(self):
        self.logContent.clear()

    def on_client_connected(self):
        # determine log path via daemon
        controlPath = self.client.eval("config.nicos_root", "")
        loggingPath = self.client.eval("config.logging_path", "")

        self._logPath = os.path.join(controlPath, loggingPath)

        # display filtered logs
        self.updateView()

    @pyqtSlot()
    def updateView(self):
        # clear displayed log content
        self.logContent.clear()

        # determine filter for logs (via gui)
        filters = self._getFilters()

        # read log files and filter content
        content = self._getFilteredLogs(filters)

        # display filtered logs
        self.logContent.setHtml(content)

    @pyqtSlot()
    def findStr(self):
        self.logContent.find(self.findLineEdit.text())

    def _getFilters(self):
        result = {"levels": []}

        # determine desired levels
        if self.levelDebugCheckBox.isChecked():
            result["levels"].append("DEBUG")
        if self.levelInfoCheckBox.isChecked():
            result["levels"].append("INFO")
        if self.levelWarningCheckBox.isChecked():
            result["levels"].append("WARNING")
        if self.levelErrorCheckBox.isChecked():
            result["levels"].append("ERROR")
        if self.levelInputCheckBox.isChecked():
            result["levels"].append("INPUT")

        # determine desired nicos service
        result["service"] = self.serviceComboBox.currentText().lower()

        # determine desired date/time range
        result["fromDateTime"] = self.dateTimeEditFrom.dateTime()
        result["toDateTime"] = self.dateTimeEditTo.dateTime()

        return result

    def _getFilteredLogs(self, filters):
        # local vars for readability
        service = filters["service"]
        fromDateTime = filters["fromDateTime"]
        toDateTime = filters["toDateTime"]

        path = os.path.join(self._logPath, service)

        result = '<pre style="font-family: monospace">'

        while True:
            # determine logfile name
            dateStr = fromDateTime.toString("yyyy-MM-dd")
            logFile = f"{service}-{dateStr}.log"

            # determine logfile path
            logFile = os.path.join(path, logFile)

            # if logfile for given date exists, read and filter content
            if os.path.exists(logFile):
                result += self._getFilteredFileContent(logFile, fromDateTime, filters)

            if fromDateTime.daysTo(toDateTime) <= 0:
                break

            fromDateTime = fromDateTime.addDays(1)

        result += "</pre>"
        return result

    def _getFilteredFileContent(self, path, fileDate, filters):
        # local vars for readability
        fromDateTime = filters["fromDateTime"]
        toDateTime = filters["toDateTime"]
        levels = filters["levels"]

        result = []
        dateStr = fileDate.toString("yyyy-MM-dd ")

        with open(path, encoding="utf-8", errors="replace") as f:
            # store if last line was added,
            # this is used to filter tracebacks etc properly
            lastLineAdded = False
            lastLevel = ""

            for line in f:
                # split line into:
                # time, level, service, msg
                parts = [part.strip() for part in line.split(" : ")]

                # append line continuations
                if len(parts) < 2:
                    if lastLineAdded:
                        result.append(self._colorizeLevel(line, lastLevel))
                    continue

                dateTime = QDateTime.fromString(parts[0], "HH:mm:ss,zzz")
                dateTime.setDate(fileDate.date())
                level = parts[1]

                # check time
                if fromDateTime.secsTo(dateTime) < 0 or toDateTime.secsTo(dateTime) > 0:
                    lastLineAdded = False
                    continue

                # check level
                if level not in levels:
                    lastLineAdded = False
                    continue

                # add current day to the line
                line = dateStr + line

                result.append(self._colorizeLevel(line, level))
                lastLineAdded = True
                lastLevel = level

        return "".join(result)

    STYLES = {
        "DEBUG": "color: darkgray",
        "WARNING": "color: fuchsia",
        "ERROR": "color: red; font-weight: bold",
    }

    def _colorizeLevel(self, line, level):
        style = self.STYLES.get(level, "")
        if style:
            return f'<span style="{style}">{html.escape(line)}</span>'
        return html.escape(line)

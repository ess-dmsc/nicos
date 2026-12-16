"""Dialog for entering authentication data."""

from nicos.clients.base import ConnectionData
from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import (
    QDialog,
    QEvent,
    QIntValidator,
    QLineEdit,
    QObject,
    QPixmap,
    QSize,
    Qt,
    pyqtSlot,
)
from nicos.protocols.daemon.classic import DEFAULT_PORT
from nicos.utils import findResource


class PinCodeDialog(QDialog):
    def __init__(self, parent, user_id):
        QDialog.__init__(self, parent)
        loadUi(self, findResource("nicos_ess/gui/dialogs/pincode.ui"))
        self.txt_pincode.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_pincode.setValidator(QIntValidator())
        self.txt_pincode.setMaxLength(4)
        self.resize(QSize(self.width(), self.minimumSize().height()))

    @pyqtSlot()
    def on_btn_cancel_clicked(self):
        self.close()

    @pyqtSlot()
    def on_btn_ok_clicked(self):
        if len(self.txt_pincode.text()) < 4:
            return
        self.accept()


class CardConnectionDialog(QDialog):
    """A dialog to request connection parameters."""

    @classmethod
    def getConnectionData(cls, parent, connpresets, default_server, default_user):
        self = cls(parent, connpresets)
        ret = self.exec()
        if ret != QDialog.DialogCode.Accepted:
            return None, None, None, "", "", ""
        if self.user_id is None:
            return None
        try:
            host, port = default_server.split(":")
            port = int(port)
        except ValueError:
            host = default_server
            port = DEFAULT_PORT
        new_data = ConnectionData(host, port, self.user_id, "")
        return None, new_data, None, "", "", ""

    def __init__(self, parent, connpresets):
        QDialog.__init__(self, parent)
        loadUi(self, findResource("nicos_ess/gui/dialogs/auth_card.ui"))
        if hasattr(parent, "facility_logo") and parent.facility_logo:
            self.logoLabel.setPixmap(QPixmap(parent.facility_logo))
        self.user_id = None

        self.btn_use_login.installEventFilter(
            SwipeCardReader(self, lambda s: self.request_pincode(s))
        )

        self.resize(QSize(self.width(), self.minimumSize().height()))

    def request_pincode(self, user_id):
        pincode = PinCodeDialog(self, user_id)
        if pincode.exec() == QDialog.DialogCode.Accepted:
            self.user_id = user_id
            self.accept()


class SwipeCardReader(QObject):
    def __init__(self, parent, callback):
        QObject.__init__(self, parent)
        self.callback = callback
        self.current_id = ""

    def eventFilter(self, source, event):
        num_keys = {48 + x for x in range(10)}
        if event.type() == QEvent.Type.KeyPress and event.key() in {
            Qt.Key.Key_Enter,
            Qt.Key.Key_Return,
        }:
            self.callback(self.current_id)
            self.current_id = ""
            return True
        elif event.type() == QEvent.Type.KeyPress and event.key() in num_keys:
            self.current_id += chr(event.key())
            return True

        return QObject.eventFilter(self, source, event)

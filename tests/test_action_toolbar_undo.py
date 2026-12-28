import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtWidgets

from action_toolbar import ActionToolBar


_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_toolbar_exposes_undo_action_and_emits_signal():
    toolbar = ActionToolBar()
    calls = []
    toolbar.undo_clicked.connect(lambda: calls.append("undo"))

    assert toolbar.action_undo.text() in {"Deshacer", "Undo"}
    assert not toolbar.action_undo.isEnabled()

    toolbar.action_undo.setEnabled(True)
    toolbar.action_undo.trigger()

    assert calls == ["undo"]
    toolbar.deleteLater()
    _APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    _APP.processEvents()

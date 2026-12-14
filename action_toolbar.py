from PyQt6 import QtCore, QtWidgets, QtGui
from PyQt6.QtWidgets import QToolBar
from PyQt6.QtCore import Qt

from localization import LocalizationManager
from drag_label_widget import DragLabel


class ActionToolBar(QToolBar):
    """
    Barra de herramientas superior con acciones principales y acciones nativas de archivo.
    Las acciones de funcionalidades integradas se registran como QAction para que QToolBar gestione sus botones.
    """
    reload_clicked = QtCore.pyqtSignal()
    undo_clicked = QtCore.pyqtSignal()
    open_clicked = QtCore.pyqtSignal()
    delete_clicked = QtCore.pyqtSignal()
    flat_folder_clicked = QtCore.pyqtSignal()
    edit_metadata_clicked = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("Action ToolBar", parent)
        self.loc = LocalizationManager()
        self._feature_actions: list[QtGui.QAction] = []
        self._feature_separator: QtGui.QAction | None = None
        self._build_ui()

    def _build_ui(self):
        self.setMovable(False)
        self.setFloatable(False)
        self.setObjectName("ActionToolBar")
        # Keep the toolbar shrinkable so Qt can reserve space for its native
        # overflow control instead of letting the control protrude.
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.setMinimumWidth(0)
        self.setContentsMargins(0, 0, 0, 0)
        self.setStyleSheet(
            "QToolButton { height: 30px; }"
            "QToolButton#qt_toolbar_ext_button {"
            " min-width: 28px;"
            " max-width: 28px;"
            " min-height: 26px;"
            " max-height: 26px;"
            " padding: 0px;"
            " margin: 0px;"
            " font-weight: 700;"
            "}"
        )

        # 1. Widget de arrastre (DragLabel)
        self.drag_icon = DragLabel()
        self.drag_icon.setEnabled(False)
        self.addWidget(self.drag_icon)

        self.addSeparator()

        # 2. Acciones nativas de la barra
        self.action_reload = self.addAction(self.loc.get("btn_reload"))
        self.action_reload.setToolTip(self.loc.get("tooltip_reload"))
        self.action_reload.triggered.connect(self.reload_clicked.emit)

        self.action_undo = self.addAction(self.loc.get("btn_history"))
        self.action_undo.triggered.connect(self.undo_clicked.emit)
        self.action_undo.setEnabled(False)

        self.action_open = self.addAction(self.loc.get("btn_open"))
        self.action_open.triggered.connect(self.open_clicked.emit)

        self.action_delete = self.addAction(self.loc.get("btn_header_delete"))
        self.action_delete.triggered.connect(self.delete_clicked.emit)

        self.action_flat_folder = self.addAction("Flat Folder")
        self.action_flat_folder.triggered.connect(self.flat_folder_clicked.emit)
        self.action_flat_folder.setVisible(False)

        self.action_edit_metadata = self.addAction("Edit metadata")
        self.action_edit_metadata.triggered.connect(self.edit_metadata_clicked.emit)
        self.action_edit_metadata.setVisible(False)

        self._configure_overflow_button()

    def _configure_overflow_button(self):
        """Use a compact ellipsis label for QToolBar's native overflow menu button."""
        overflow_button = self.findChild(
            QtWidgets.QToolButton, "qt_toolbar_ext_button"
        )
        if overflow_button is None:
            return

        overflow_button.setArrowType(Qt.ArrowType.NoArrow)
        overflow_button.setIcon(QtGui.QIcon())
        # A single ellipsis glyph renders the three-dot affordance without
        # requiring a wide control at the edge of a narrow toolbar.
        overflow_button.setText("…")
        overflow_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        overflow_button.setFixedSize(28, 26)
        overflow_button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        overflow_font = QtGui.QFont("Segoe UI")
        overflow_font.setPointSize(14)
        overflow_font.setBold(True)
        overflow_button.setFont(overflow_font)
        overflow_button.setStyleSheet(
            "QToolButton { padding: 0px; margin: 0px; "
            "min-width: 28px; max-width: 28px; "
            "min-height: 26px; max-height: 26px; }"
        )
        overflow_button.setToolTip("Más acciones")
        overflow_button.setAccessibleName("Más acciones")
        overflow_button.updateGeometry()
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._configure_overflow_button()

    def clear_feature_actions(self):
        """Remove native file-feature actions and their optional menus from the toolbar."""
        for action in self._feature_actions:
            menu = action.menu()
            if menu is not None:
                action.setMenu(None)
                menu.deleteLater()
            self.removeAction(action)
            action.deleteLater()
        self._feature_actions.clear()

        if self._feature_separator is not None:
            self.removeAction(self._feature_separator)
            self._feature_separator.deleteLater()
            self._feature_separator = None

    def add_feature_action(self, text: str) -> QtGui.QAction:
        """Append a native file-feature QAction to this toolbar and return it for configuration."""
        if not self._feature_actions:
            self._feature_separator = self.addSeparator()
        action = self.addAction(text)
        action.setProperty("catchEtudeFeatureAction", True)
        self._feature_actions.append(action)
        return action

    def set_feature_action_menu(self, action: QtGui.QAction, menu: QtWidgets.QMenu):
        """Attach a native QMenu to an action and use an instant-popup tool button."""
        menu.setParent(self)
        action.setMenu(menu)
        tool_button = self.widgetForAction(action)
        if isinstance(tool_button, QtWidgets.QToolButton):
            tool_button.setPopupMode(
                QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup
            )

    def retranslate_ui(self):
        self.action_reload.setText(self.loc.get("btn_reload"))
        self.action_reload.setToolTip(self.loc.get("tooltip_reload"))
        self.action_undo.setText(self.loc.get("btn_history"))
        self.action_open.setText(self.loc.get("btn_open"))
        self.action_delete.setText(self.loc.get("btn_header_delete"))
        self.action_flat_folder.setText("Flat Folder")
        self.action_edit_metadata.setText("Edit metadata")

    def set_file(self, p):
        if self.drag_icon:
            self.drag_icon.set_file(p)

    def clear(self):
        if self.drag_icon:
            self.drag_icon.set_file(None)

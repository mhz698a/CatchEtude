from PyQt6 import QtCore, QtWidgets, QtGui
from PyQt6.QtWidgets import QToolBar, QProxyStyle, QStyle
from PyQt6.QtCore import Qt

from localization import LocalizationManager
from drag_label_widget import DragLabel


class _ActionToolBarStyle(QProxyStyle):
    """Informa a QToolBarLayout el ancho exacto del botón de desbordamiento para evitar recortes."""

    def __init__(self, style=None, ext_width: int = 24):
        super().__init__(style)
        self._ext_width = ext_width

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PixelMetric.PM_ToolBarExtensionExtent:
            return self._ext_width
        return super().pixelMetric(metric, option, widget)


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

    _OVERFLOW_WIDTH = 24

    def __init__(self, parent=None):
        super().__init__("Action ToolBar", parent)
        self.loc = LocalizationManager()
        self._feature_actions: list[QtGui.QAction] = []
        self._feature_separator: QtGui.QAction | None = None
        self._toolbar_style = _ActionToolBarStyle(self.style(), self._OVERFLOW_WIDTH)
        self.setStyle(self._toolbar_style)
        self._build_ui()

    def _build_ui(self):
        self.setMovable(False)
        self.setFloatable(False)
        self.setObjectName("ActionToolBar")
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.setMinimumWidth(0)
        self.setContentsMargins(0, 0, 0, 0)
        self.setStyleSheet(
            "QToolButton { height: 20px; }"
            f"QToolButton#qt_toolbar_ext_button {{"
            f" min-width: {self._OVERFLOW_WIDTH}px;"
            f" max-width: {self._OVERFLOW_WIDTH}px;"
            f" padding: 0px;"
            f" margin: 0px;"
            f" font-weight: 700;"
            f"}}"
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
        """Configura el botón nativo de desbordamiento con la misma altura que el resto."""
        overflow_button = self.findChild(
            QtWidgets.QToolButton, "qt_toolbar_ext_button"
        )
        if overflow_button is None:
            return

        overflow_button.setArrowType(Qt.ArrowType.NoArrow)
        overflow_button.setIcon(QtGui.QIcon())
        overflow_button.setText("…")
        overflow_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        overflow_button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )

        # Iguala la altura exacta a la de los demás botones de acción ya creados
        ref_widget = self.widgetForAction(self.action_reload)
        if ref_widget is not None and ref_widget.height() > 0:
            overflow_button.setFixedSize(self._OVERFLOW_WIDTH, ref_widget.height())
        else:
            overflow_button.setFixedWidth(self._OVERFLOW_WIDTH)

        overflow_font = QtGui.QFont("Segoe UI")
        overflow_font.setPointSize(11)
        overflow_font.setBold(True)
        overflow_button.setFont(overflow_font)

        overflow_button.setStyleSheet(
            f"QToolButton {{"
            f" padding: 0px 0px 2px 0px;"
            f" margin: 0px;"
            f" min-width: {self._OVERFLOW_WIDTH}px;"
            f" max-width: {self._OVERFLOW_WIDTH}px;"
            f"}}"
        )
        overflow_button.setToolTip("Más acciones")
        overflow_button.setAccessibleName("Más acciones")

        if self.layout() is not None:
            self.layout().invalidate()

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
"""
Module for managing a list of buttons for fast file movement.
Módulo para gestionar una lista de botones para el movimiento rápido de archivos.
"""

from PyQt6 import QtWidgets, QtCore, QtGui
from PyQt6.QtWidgets import QScroller, QScrollerProperties
from ui_utils_mgr import load_stylesheet
from theme_manager import contrasting_text_color


# Ajustes de presentación HSV para los botones de clasificación.
# Los deltas usan la escala QColor HSV de Qt (0–255) y no alteran el color guardado.
CLASSIFICATION_DARK_SATURATION_DELTA = 18
CLASSIFICATION_DARK_BRIGHTNESS_DELTA = 16
CLASSIFICATION_LIGHT_SATURATION_DELTA = -12
CLASSIFICATION_LIGHT_BRIGHTNESS_DELTA = -18


def _classification_button_color(color: str | QtGui.QColor) -> QtGui.QColor:
    """Return a slightly tuned display color without changing the stored classification color."""
    base = QtGui.QColor(color)
    if not base.isValid():
        return base

    hue, saturation, value, alpha = base.getHsv()
    if contrasting_text_color(base) == "#FFFFFF":
        # Dark backgrounds gain a touch of brightness and saturation.
        saturation = max(
            0, min(255, saturation + CLASSIFICATION_DARK_SATURATION_DELTA)
        )
        value = max(
            0, min(255, value + CLASSIFICATION_DARK_BRIGHTNESS_DELTA)
        )
    else:
        # Light backgrounds are softened slightly to keep the button restrained.
        saturation = max(
            0, min(255, saturation + CLASSIFICATION_LIGHT_SATURATION_DELTA)
        )
        value = max(
            0, min(255, value + CLASSIFICATION_LIGHT_BRIGHTNESS_DELTA)
        )

    adjusted = QtGui.QColor()
    adjusted.setHsv(hue, saturation, value, alpha)
    return adjusted


def _classification_button_stylesheet(color: str | None) -> str:
    """Build a classification-colored style with a subtle luminance-aware finish."""
    if not color:
        return load_stylesheet("subfolder_list.css")

    original = QtGui.QColor(color)
    if not original.isValid():
        return load_stylesheet("subfolder_list.css")

    base = _classification_button_color(original)
    base_text = contrasting_text_color(base)
    is_dark_background = base_text == "#FFFFFF"
    hover = base.lighter(115) if is_dark_background else base.darker(108)
    pressed = base.darker(125) if is_dark_background else base.lighter(108)
    disabled = QtGui.QColor(base)
    hue, saturation, value, alpha = disabled.getHsv()
    saturation = max(0, min(255, round(saturation * 0.30)))
    value = max(0, min(255, round(value * (0.78 if is_dark_background else 1.08))))
    disabled.setHsv(hue, saturation, value, alpha)

    border = base.darker(125)
    hover_border = hover.lighter(120) if is_dark_background else hover.darker(120)
    pressed_border = pressed.darker(145) if is_dark_background else pressed.lighter(120)
    base_hex = base.name(QtGui.QColor.NameFormat.HexRgb)
    hover_hex = hover.name(QtGui.QColor.NameFormat.HexRgb)
    pressed_hex = pressed.name(QtGui.QColor.NameFormat.HexRgb)
    disabled_hex = disabled.name(QtGui.QColor.NameFormat.HexRgb)
    border_hex = border.name(QtGui.QColor.NameFormat.HexRgb)
    hover_border_hex = hover_border.name(QtGui.QColor.NameFormat.HexRgb)
    pressed_border_hex = pressed_border.name(QtGui.QColor.NameFormat.HexRgb)

    hover_text = contrasting_text_color(hover)
    pressed_text = contrasting_text_color(pressed)
    disabled_text = contrasting_text_color(disabled)

    return f"""
QPushButton {{
    text-align: left;
    background-color: {base_hex};
    color: {base_text};
    border: 1px solid {border_hex};
    border-radius: 4px;
}}
QPushButton:hover {{
    background-color: {hover_hex};
    color: {hover_text};
    border-color: {hover_border_hex};
}}
QPushButton:pressed {{
    background-color: {pressed_hex};
    color: {pressed_text};
    border-color: {pressed_border_hex};
}}
QPushButton:disabled {{
    background-color: {disabled_hex};
    color: {disabled_text};
    border: 1px dashed {border_hex};
}}
"""

class SubfolderButton(QtWidgets.QPushButton):
    """
    A custom button that can display up to three lines of text with different styles.
    Botón personalizado que puede mostrar hasta tres líneas de texto con diferentes estilos.
    """
    rightClicked = QtCore.pyqtSignal(str, QtCore.QPoint)

    def __init__(self, name, parent=None, item_key=None, tooltip=None):
        super().__init__(parent)
        self.name = name
        self.item_key = str(item_key if item_key is not None else name)
        self.setToolTip(str(tooltip or name))
        
        self._root_layout = QtWidgets.QHBoxLayout(self)
        self._root_layout.setContentsMargins(8, 2, 8, 2)
        self._root_layout.setSpacing(8)
        self._root_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignVCenter)

        self.icon_label = QtWidgets.QLabel()
        self.icon_label.setFixedSize(40, 40)
        self.icon_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet("background: transparent; border: none;")
        self.icon_label.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        self.icon_label.hide()
        self._root_layout.addWidget(self.icon_label, 0)

        self.text_container = QtWidgets.QWidget(self)
        self._layout = QtWidgets.QVBoxLayout(self.text_container)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignVCenter)

        self.lbl_name = QtWidgets.QLabel(name)
        self.lbl_name.setStyleSheet(load_stylesheet("subfolder_list_lbl_name.css"))
        self.lbl_name.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._layout.addWidget(self.lbl_name)
        
        self.lbl_extra1 = QtWidgets.QLabel("")
        self.lbl_extra1.setStyleSheet(load_stylesheet("subfolder_list_lbl_extra1.css"))
        self.lbl_extra1.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.lbl_extra1.hide()
        self._layout.addWidget(self.lbl_extra1)
        
        self.lbl_extra2 = QtWidgets.QLabel("")
        self.lbl_extra2.setStyleSheet(load_stylesheet("subfolder_list_lbl_extra2.css"))
        self.lbl_extra2.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.lbl_extra2.hide()
        self._layout.addWidget(self.lbl_extra2)
        self._root_layout.addWidget(self.text_container, 1)

        self._stable_height = 30
        self.setFixedHeight(30)
        self.setStyleSheet(load_stylesheet("subfolder_list.css"))
        self._classification_accent: str | None = None

    def set_classification_accent(self, color: str | None) -> None:
        """Apply the classification emphasis color to this button and its text."""
        normalized = str(color or "").strip() or None
        if normalized:
            candidate = QtGui.QColor(normalized)
            if not candidate.isValid():
                return
            normalized = candidate.name(QtGui.QColor.NameFormat.HexRgb)

        self._classification_accent = normalized
        self.setStyleSheet(_classification_button_stylesheet(normalized))

        if normalized is None:
            self.lbl_name.setStyleSheet(
                load_stylesheet("subfolder_list_lbl_name.css")
            )
            self.lbl_extra1.setStyleSheet(
                load_stylesheet("subfolder_list_lbl_extra1.css")
            )
            self.lbl_extra2.setStyleSheet(
                load_stylesheet("subfolder_list_lbl_extra2.css")
            )
            return

        foreground = contrasting_text_color(_classification_button_color(normalized))
        self.lbl_name.setStyleSheet(
            f"color: {foreground}; font-weight: normal; "
            "background: transparent; border: none;"
        )
        self.lbl_extra1.setStyleSheet(
            f"color: {foreground}; font-style: italic; "
            "background: transparent; border: none;"
        )
        self.lbl_extra2.setStyleSheet(
            f"color: {foreground}; background: transparent; border: none;"
        )

    def set_icon(self, pixmap: QtGui.QPixmap | None) -> None:
        """Display a square character thumbnail beside the folder's text."""
        if pixmap is None or pixmap.isNull():
            self.icon_label.clear()
            self.icon_label.hide()
            return

        self.icon_label.setPixmap(
            pixmap.scaled(
                self.icon_label.size(),
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.icon_label.show()
        self._stable_height = max(self._stable_height, 48)
        self._apply_height()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            self.rightClicked.emit(self.item_key, event.globalPosition().toPoint())
            event.accept()
        else:
            super().mousePressEvent(event)

    def set_data(self, line2=None, line3=None):
        if line2 is not None:
            self.lbl_extra1.setText(line2)
            if line2:
                self._stable_height = max(self._stable_height, 45)
            if line2 or self._stable_height > 30:
                self.lbl_extra1.show()
            else:
                self.lbl_extra1.hide()

        if line3 is not None:
            self.lbl_extra2.setText(line3)
            if line3:
                self._stable_height = max(self._stable_height, 60)
            if line3 or self._stable_height == 60:
                self.lbl_extra2.show()
            else:
                self.lbl_extra2.hide()

        self._apply_height(line2, line3)

    def _apply_height(self, line2=None, line3=None, reserve_height=None):
        if reserve_height is not None:
            self._stable_height = reserve_height
            self.setFixedHeight(reserve_height)
            return

        self.setFixedHeight(self._stable_height)

    def set_loading_placeholder(self, line2="Cargando...", line3=None, reserve_height=None):
        self.lbl_extra1.setText(line2)
        self.lbl_extra1.show()

        if line3 is not None:
            self.lbl_extra2.setText(line3)
            self.lbl_extra2.show()
        else:
            self.lbl_extra2.hide()

        self._apply_height(line2, line3, reserve_height)
        

class SubfolderButtonList(QtWidgets.QScrollArea):
    """
    A widget that displays a list of buttons, one for each subfolder.
    Un widget que muestra una lista de botones, uno para cada subcarpeta.
    """
    clicked = QtCore.pyqtSignal(str)
    rightClicked = QtCore.pyqtSignal(str, QtCore.QPoint)
    emptyCreateClicked = QtCore.pyqtSignal()
    emptyOpenBaseClicked = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.container = QtWidgets.QWidget()
        self._background_targets = (self.viewport(), self.container)
        self._default_background_palettes = {
            id(widget): QtGui.QPalette(widget.palette())
            for widget in self._background_targets
        }
        self._default_background_auto_fill = {
            id(widget): widget.autoFillBackground()
            for widget in self._background_targets
        }
        self._background_color = None
        self.setMaximumHeight(430)
        self.setMinimumHeight(300)
        self.setMinimumWidth(330)
        self.layout = QtWidgets.QVBoxLayout(self.container)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(2)
        self.layout.addStretch()
        self.setWidget(self.container)
        
        self.scroller = QScroller.scroller(self.viewport())
        self.scroller.grabGesture(
            self.viewport(), 
            QScroller.ScrollerGestureType.LeftMouseButtonGesture
        )
        
        props = self.scroller.scrollerProperties()
        props.setScrollMetric(QScrollerProperties.ScrollMetric.MousePressEventDelay, 0.1)
        props.setScrollMetric(QScrollerProperties.ScrollMetric.MinimumVelocity, 0.05)
        self.scroller.setScrollerProperties(props)
        
        self._enabled = True
        self._buttons = {} # name -> SubfolderButton
        self._empty_button = None
        

    def set_background_color(self, color: str | None) -> bool:
        """Apply the classification color to the list surface and its subfolder buttons."""
        normalized = str(color or "").strip()
        qcolor = QtGui.QColor(normalized) if normalized else QtGui.QColor()
        if normalized and not qcolor.isValid():
            return False

        self._background_color = normalized or None
        for button in self._buttons.values():
            button.set_classification_accent(self._background_color)

        for widget in self._background_targets:
            if qcolor.isValid():
                palette = widget.palette()
                palette.setColor(QtGui.QPalette.ColorRole.Base, qcolor)
                palette.setColor(QtGui.QPalette.ColorRole.Window, qcolor)
                widget.setPalette(palette)
                widget.setAutoFillBackground(True)
            else:
                widget.setPalette(self._default_background_palettes[id(widget)])
                widget.setAutoFillBackground(
                    self._default_background_auto_fill[id(widget)]
                )
            widget.update()
        self.viewport().update()
        return True

    def clear(self):
        """Removes all buttons from the list."""
        while self.layout.count() > 1: # Keep the stretch
            item = self.layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._buttons = {}
        self._empty_button = None


    def add_subfolders(self, subfolders: list[str]):
        """Adds a button for each filesystem subfolder in the list."""
        self.clear()
        for name in subfolders:
            btn = SubfolderButton(name)
            btn.set_classification_accent(self._background_color)
            btn.clicked.connect(
                lambda checked=False, key=name: self.clicked.emit(key)
            )
            btn.rightClicked.connect(
                lambda key, pos: self.rightClicked.emit(key, pos)
            )
            self.layout.insertWidget(self.layout.count() - 1, btn)
            self._buttons[name] = btn

        self.setEnabled(self._enabled)

    def add_items(self, items: list[dict]):
        """Add folder-like buttons whose stable keys are separate from labels.

        Pinned destinations can share the same directory name when they point
        to different parent paths, so their registry IDs—not labels—identify
        click and context-menu actions.
        """
        self.clear()
        for item in items:
            key = str(item["id"])
            name = str(item["name"])
            tooltip = str(item.get("path") or name)
            btn = SubfolderButton(
                name,
                item_key=key,
                tooltip=tooltip,
            )
            btn.set_classification_accent(self._background_color)
            btn.clicked.connect(
                lambda checked=False, item_key=key: self.clicked.emit(item_key)
            )
            btn.rightClicked.connect(
                lambda item_key, pos: self.rightClicked.emit(item_key, pos)
            )
            self.layout.insertWidget(self.layout.count() - 1, btn)
            self._buttons[key] = btn

        self.setEnabled(self._enabled)
        
    def update_button_icon(self, name: str, image) -> bool:
        """Apply an asynchronously decoded QImage/QPixmap to a folder button."""
        button = self._buttons.get(name)
        if button is None:
            return False

        if isinstance(image, QtGui.QImage):
            pixmap = QtGui.QPixmap.fromImage(image)
        elif isinstance(image, QtGui.QPixmap):
            pixmap = image
        else:
            return False

        if pixmap.isNull():
            return False
        button.set_icon(pixmap)
        return True

    def show_empty_placeholder(
        self,
        text: str,
        open_container_text: str = "Abrir carpeta contenedora",
    ):
        """Show create and open-container actions when there are no subfolders."""
        self.clear()

        for label, signal in (
            (text, self.emptyCreateClicked),
            (open_container_text, self.emptyOpenBaseClicked),
        ):
            btn = QtWidgets.QPushButton(label)
            btn.setFixedHeight(34)
            btn.setStyleSheet(
                _classification_button_stylesheet(self._background_color)
                if self._background_color
                else load_stylesheet("subfolder_list_item.css")
            )
            btn.clicked.connect(
                lambda checked=False, action=signal: action.emit()
            )
            self.layout.insertWidget(self.layout.count() - 1, btn)
        self._empty_button = None
        self.setEnabled(self._enabled)

    def show_message_placeholder(self, text: str):
        """Show a centered, non-interactive message in place of subfolder buttons."""
        self.clear()
        label = QtWidgets.QLabel(text)
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        label.setFixedHeight(34)
        label.setEnabled(False)
        self.layout.insertWidget(self.layout.count() - 1, label)
        self._empty_button = label
        self.setEnabled(self._enabled)

    def show_loading_placeholder(self, text: str):
        """Show a non-interactive placeholder while a background scan enumerates folders."""
        self.show_message_placeholder(text)

    def update_button(self, name: str, line2=None, line3=None):
        """Updates a specific button by folder name."""
        if name in self._buttons:
            self._buttons[name].set_data(line2, line3)

    def setEnabled(self, enabled: bool):
        self._enabled = enabled
        
        # Save current scroll position
        vbar = self.verticalScrollBar()
        scroll_pos = vbar.value()
        
        # Update all buttons
        for i in range(self.layout.count()):
            item = self.layout.itemAt(i)
            widget = item.widget()
            if widget:
                is_message = widget is self._empty_button and isinstance(
                    widget, QtWidgets.QLabel
                )
                widget.setEnabled(enabled and not is_message)
        
        super().setEnabled(enabled)
        
        # Restore scroll position
        vbar.setValue(scroll_pos)

    def set_loading_placeholder(self, line2="Cargando...", line3=None, reserve_height=None):
        for btn in self._buttons.values():
            btn.set_loading_placeholder(line2, line3, reserve_height)
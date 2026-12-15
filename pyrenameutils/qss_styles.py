QSS = """
QWidget {
    background-color: palette(window);
    color: palette(window-text);
    font-size: 9pt;
}
QLineEdit, QComboBox {
    background-color: palette(base);
    color: palette(text);
    border: 1px solid palette(mid);
    padding: 6px;
}
QComboBox QAbstractItemView {
    background-color: palette(window);
    border: 1px solid palette(mid);
    color: palette(window-text);
    selection-background-color: palette(highlight);
    selection-color: palette(highlighted-text);
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 30px;
}
QPushButton {
    background-color: palette(button);
    color: palette(button-text);
    border: 1px solid palette(mid);
    padding: 6px 14px;
}
QPushButton:hover {
    background-color: palette(alternate-base);
}
QPushButton:pressed {
    background-color: palette(mid);
}
QCheckBox {
    padding: 4px;
}
QLabel {
    padding-bottom: 4px;
}
"""

"""Tema escuro e utilidades de cor."""

from PySide6.QtGui import QColor

APP_STYLESHEET = """
QMainWindow, QDialog { background: #1d1f22; color: #e6e6e6; }
QWidget { color: #e6e6e6; font-size: 10pt; }
QMenuBar { background: #16181a; }
QMenuBar::item:selected, QMenu::item:selected { background: #3a6ea5; }
QMenu { background: #22252a; border: 1px solid #333; }
QToolBar { background: #16181a; border: none; spacing: 8px; padding: 4px; }
QStatusBar { background: #16181a; color: #9aa0a6; }
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background: #2a2d32; border: 1px solid #3a3e44; border-radius: 4px; padding: 3px 6px;
}
QPushButton, QToolButton {
    background: #2f3338; border: 1px solid #454a51; border-radius: 4px; padding: 5px 12px;
}
QToolButton::menu-indicator { image: none; }
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { color: #7a7f86; }
QPushButton:hover, QToolButton:hover { background: #3a3f45; }
QPushButton:checked { background: #3a6ea5; }
QTreeWidget, QListWidget { background: #202326; border: none; color: #e6e6e6; }
QListWidget::item { padding: 4px; }
QListWidget::item:selected { background: #3a6ea5; }
QTreeWidget::item { padding: 4px; }
QTreeWidget::item:selected { background: #3a6ea5; }
QTableWidget { background: #202326; border: 1px solid #3a3e44; gridline-color: #333; }
QTableWidget::item:selected { background: #3a6ea5; }
QHeaderView::section { background: #16181a; color: #9aa0a6; border: none; padding: 4px; }
QScrollArea { border: none; }
QProgressBar { background: #111; border: 1px solid #333; border-radius: 2px; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #2ecc71, stop:0.75 #f1c40f, stop:1 #e74c3c); }
QGroupBox { border: 1px solid #3a3e44; border-radius: 6px; margin-top: 10px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; }
"""


def text_color_for(background: str) -> QColor:
    c = QColor(background)
    luminance = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
    return QColor("#111111") if luminance > 150 else QColor("#f2f2f2")

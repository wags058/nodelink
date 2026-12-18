"""Application-wide light and dark palettes; device behavior stays separate."""

from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette

from nodelink.ui.window_style import apply_native_window_style

LIGHT = {
    "window": "#f3f6fa",
    "text": "#202f43",
    "surface": "#ffffff",
    "muted": "#637389",
    "border": "#dce4ed",
    "badge": "#e6ecf3",
    "success_text": "#12615e",
    "success_bg": "#d9efea",
    "input_border": "#cbd6e2",
    "hover": "#edf3f8",
    "hover_border": "#a2b5c9",
    "pressed": "#dce7f0",
    "disabled_bg": "#edf1f5",
    "disabled_text": "#98a4b3",
    "disabled_border": "#e0e6ed",
    "primary": "#147d82",
    "primary_hover": "#106b70",
    "primary_disabled": "#b5d0d1",
    "primary_disabled_text": "#f4f8f8",
    "selection": "#dcefed",
    "selection_text": "#174e51",
    "tab_hover": "#e8eef5",
    "status": "#eaf0f6",
    "error_text": "#a23642",
    "error_bg": "#fbecef",
    "scroll": "#b6c5d4",
    "accent": "#147d82",
}
DARK = {
    "window": "#101b29",
    "text": "#e3ebf5",
    "surface": "#172638",
    "muted": "#a1b2c7",
    "border": "#2d4158",
    "badge": "#24364b",
    "success_text": "#86ddd2",
    "success_bg": "#173e3f",
    "input_border": "#354d66",
    "hover": "#21364b",
    "hover_border": "#4b6b87",
    "pressed": "#294359",
    "disabled_bg": "#152335",
    "disabled_text": "#6f839a",
    "disabled_border": "#283b51",
    "primary": "#147d82",
    "primary_hover": "#198b91",
    "primary_disabled": "#224a50",
    "primary_disabled_text": "#79999e",
    "selection": "#214e55",
    "selection_text": "#d2f1ed",
    "tab_hover": "#1b2e43",
    "status": "#132235",
    "error_text": "#ffb4bf",
    "error_bg": "#482c39",
    "scroll": "#425a73",
    "accent": "#67d6ce",
}
STYLES = Template("""
        QWidget { color: $text; font-size: 10pt; }
        QMainWindow, QStackedWidget { background: $window; }
        QLabel { background: transparent; }
        QLabel#contextTitle { font-size: 15pt; font-weight: 600; }
        QLabel#pageTitle { font-size: 24pt; font-weight: 600; }
        QLabel#cardTitle { font-size: 13pt; font-weight: 600; }
        QLabel#muted { color: $muted; }
        QLabel#metricValue { font-size: 20pt; font-weight: 600; }
        QLabel#connectionStatus {
            color: $muted; background: $badge; padding: 6px 12px;
            border-radius: 12px;
        }
        QLabel#connectionStatus[connected="true"] {
            color: $success_text; background: $success_bg;
        }
        QFrame#card, QFrame#statusStrip, QFrame#sequenceControls {
            background: $surface; border: 1px solid $border; border-radius: 12px;
        }
        QFrame#discoveryCard {
            background: $surface; border: 1px solid $border; border-radius: 18px;
        }
        QLabel#featureTitle { font-size: 18pt; font-weight: 600; }
        QFrame#aiMetric {
            background: $surface; border: 1px solid $border; border-radius: 10px;
        }
        QLabel#aiValue { font-size: 20pt; font-weight: 600; }
        QLabel#aiHeadline { font-size: 15pt; font-weight: 600; }
        QTabWidget#aiSteps::pane { border: none; }
        QTabWidget#aiSteps QTabBar::tab { padding: 9px 14px; margin-left: 0; }
        QProgressBar#aiProgress {
            background: $badge; border: none; border-radius: 5px;
            min-height: 10px; max-height: 10px;
        }
        QProgressBar#aiProgress::chunk { background: $primary; border-radius: 5px; }
        QListWidget#aiRecordings {
            background: $surface; border: 1px solid $border; border-radius: 8px; padding: 5px;
        }

        QLabel#compactMetric { font-size: 14pt; font-weight: 600; }
        QLabel#controlCaption { font-size: 8pt; color: $muted; }
        QFrame#sequenceControls QComboBox {
            padding: 5px 10px; min-height: 18px; font-size: 9pt;
        }
        QFrame#sequenceControls QPushButton { padding: 6px 12px; min-height: 18px; }
        QPushButton {
            background: $surface; border: 1px solid $input_border; border-radius: 9px;
            padding: 8px 16px; min-height: 20px; font-weight: 600;
        }
        QPushButton:hover { background: $hover; border-color: $hover_border; }
        QPushButton:pressed { background: $pressed; }
        QPushButton:disabled { background: $disabled_bg; color: $disabled_text; border-color: $disabled_border; }
        QPushButton#primary { background: $primary; border-color: $primary; color: white; }
        QPushButton#primary:hover { background: $primary_hover; }
        QPushButton#primary:disabled { background: $primary_disabled; border-color: $primary_disabled; color: $primary_disabled_text; }
        QCheckBox { spacing: 8px; background: transparent; }
        QCheckBox::indicator {
            width: 18px; height: 18px;
            background: $surface; border: 2px solid $muted; border-radius: 4px;
        }
        QCheckBox::indicator:hover, QCheckBox:focus::indicator {
            border-color: $accent;
        }
        QCheckBox::indicator:checked {
            background: $primary; border-color: $accent;
        }
        QCheckBox:disabled { color: $disabled_text; }
        QCheckBox::indicator:disabled {
            background: $disabled_bg; border-color: $disabled_text;
        }
        QComboBox {
            background: $surface; border: 1px solid $input_border; border-radius: 9px;
            padding: 9px 12px; min-height: 22px; selection-background-color: $primary;
        }
        QComboBox:focus { border: 1px solid $primary; }
        QComboBox::drop-down { width: 26px; border: none; }
        QComboBox QAbstractItemView {
            background: $surface; color: $text; padding: 6px;
            selection-background-color: $selection; selection-color: $selection_text;
        }
        QTabBar { background: $window; border-bottom: 1px solid $border; }
        QTabBar::tab {
            padding: 12px 22px; margin-left: 5px; color: $muted;
            border-bottom: 3px solid transparent;
        }
        QTabBar::tab:selected { color: $primary; border-bottom: 3px solid $primary; font-weight: 600; }
        QTabBar::tab:hover { background: $tab_hover; }
        QStatusBar { background: $status; color: $muted; padding: 3px 10px; font-size: 9pt; }
        QStatusBar::item { border: none; }
        QLabel#errorMessage { color: $error_text; background: $error_bg; padding: 12px; border-radius: 7px; }

        QFrame#deviceSidebar { background: #182738; border-right: 1px solid #122131; }
        QFrame#deviceSidebar QLabel { color: #dce6ef; }
        QLabel#brand { font-size: 24pt; font-weight: 600; }
        QFrame#deviceSidebar QLabel#sidebarCaption {
            color: #94aabd; font-size: 8pt; font-weight: 600;
        }
        QFrame#deviceSidebar QLabel#sidebarHint { color: #a2b5c7; font-size: 9pt; }
        QFrame#deviceSidebar QComboBox {
            background: #23374b; color: #edf4fa; border-color: #354b60; font-size: 9pt;
        }
        QFrame#deviceSidebar QListWidget {
            background: transparent; border: none; outline: none; color: #dce6ef;
        }
        QFrame#deviceSidebar QListWidget::item {
            padding: 12px 8px; background: #203246; border-radius: 7px;
        }
        QFrame#deviceSidebar QListWidget::item:selected { background: #28525e; color: white; }
        QFrame#deviceSidebar QListWidget::item:hover { background: #2a4056; }
        QFrame#deviceSidebar QPushButton {
            background: #23374b; color: #e2edf6; border-color: #3a5065;
        }
        QFrame#deviceSidebar QPushButton:hover { background: #2c465c; }
        QFrame#deviceSidebar QPushButton:disabled { background: #1d2d3f; color: #667f95; border-color: #293e51; }
        QFrame#deviceSidebar QPushButton#sidebarPrimary {
            background: #167e84; color: white; border-color: #258b90;
        }
        QFrame#deviceSidebar QPushButton#sidebarPrimary:hover { background: #1b8c92; }

        QTabBar::tab:selected { color: $accent; border-bottom: 3px solid $accent; }
        QComboBox:focus, QPushButton:focus { border: 1px solid $accent; }
        QComboBox:disabled { color: $disabled_text; background: $disabled_bg; }
        QComboBox QLineEdit { background: transparent; border: none; padding: 0; }
        QScrollArea, QScrollArea > QWidget > QWidget { background: $window; }
        QTableView#diagnosticEvents, QTableView#verificationResults {
            background: $surface; alternate-background-color: $window; color: $text;
            border: 1px solid $border; border-radius: 7px; gridline-color: $border;
            selection-background-color: $selection; selection-color: $selection_text;
        }
        QTableView#diagnosticEvents QHeaderView::section,
        QTableView#verificationResults QHeaderView::section {
            background: $status; color: $muted; border: none;
            border-bottom: 1px solid $border; padding: 8px; font-weight: 600;
        }
        QToolTip { color: $text; background: $surface; border: 1px solid $border; padding: 6px; }
        QMenu { background: $surface; color: $text; border: 1px solid $border; padding: 5px; }
        QMenu::item { padding: 6px 18px; }
        QMenu::item:selected { background: $selection; color: $selection_text; }
        QScrollBar:vertical { background: $window; width: 12px; margin: 0; }
        QScrollBar::handle:vertical { background: $scroll; min-height: 26px; border-radius: 4px; margin: 2px; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
        QScrollBar:horizontal { background: $window; height: 12px; margin: 0; }
        QScrollBar::handle:horizontal { background: $scroll; min-width: 26px; border-radius: 4px; margin: 2px; }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
        QFrame#deviceSidebar QPushButton#sidebarSettings { text-align: center; padding: 7px 14px; font-weight: 500; }
        QFrame#deviceSidebar QPushButton#sidebarSettings:checked { background: #28525e; border-color: #3f7d85; color: white; }
        QFrame#deviceSidebar QScrollBar { background: #182738; }
        QFrame#deviceSidebar QScrollBar::handle { background: #425a6f; }

""")


def apply_theme(app, mode="light"):
    if mode not in ("light", "dark"):
        raise ValueError("Appearance must be light or dark.")
    colors = DARK if mode == "dark" else LIGHT
    if app.property("nodelinkTheme") is None:
        app.setStyle("Fusion")
        app.setFont(QFont("Segoe UI", 10))
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if mode == "dark" else Qt.ColorScheme.Light)
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: "window",
        QPalette.ColorRole.WindowText: "text",
        QPalette.ColorRole.Base: "surface",
        QPalette.ColorRole.AlternateBase: "window",
        QPalette.ColorRole.Text: "text",
        QPalette.ColorRole.Button: "surface",
        QPalette.ColorRole.ButtonText: "text",
        QPalette.ColorRole.Highlight: "primary",
        QPalette.ColorRole.ToolTipBase: "surface",
        QPalette.ColorRole.ToolTipText: "text",
        QPalette.ColorRole.PlaceholderText: "muted",
        QPalette.ColorRole.Light: "border",
        QPalette.ColorRole.Mid: "border",
        QPalette.ColorRole.Dark: "window",
    }
    for role, name in roles.items():
        palette.setColor(role, QColor(colors[name]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors["disabled_text"]))
    app.setPalette(palette)
    arrow = (Path(__file__).parent / "assets" / "chevron-down.svg").as_posix()
    check = (Path(__file__).parent / "assets" / "checkmark.svg").as_posix()
    app.setStyleSheet(
        STYLES.substitute(colors)
        + 'QComboBox::down-arrow { image: url("'
        + arrow
        + '"); width: 12px; height: 8px; }'
        + 'QCheckBox::indicator:checked { image: url("'
        + check
        + '"); }'
    )
    app.setProperty("nodelinkTheme", mode)
    for window in app.topLevelWidgets():
        if window.property("nodelinkWindow") and window.isVisible():
            apply_native_window_style(window)

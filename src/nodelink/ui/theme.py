"""The workbench's visual style, kept separate from device behavior."""

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette


def apply_theme(app):
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#f3f6fa"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#202f43"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#f3f6fa"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#202f43"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#202f43"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#147d82"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)
    arrow = (Path(__file__).parent / "assets" / "chevron-down.svg").as_posix()
    app.setStyleSheet("""
        QWidget { color: #202f43; font-size: 10pt; }
        QMainWindow, QStackedWidget { background: #f3f6fa; }
        QLabel { background: transparent; }
        QLabel#contextTitle { font-size: 15pt; font-weight: 600; }
        QLabel#pageTitle { font-size: 24pt; font-weight: 600; }
        QLabel#cardTitle { font-size: 13pt; font-weight: 600; }
        QLabel#muted { color: #637389; }
        QLabel#metricValue { font-size: 20pt; font-weight: 600; }
        QLabel#connectionStatus {
            color: #637389; background: #e6ecf3; padding: 6px 12px;
            border-radius: 12px;
        }
        QLabel#connectionStatus[connected="true"] {
            color: #12615e; background: #d9efea;
        }
        QFrame#card, QFrame#statusStrip, QFrame#sequenceControls {
            background: white; border: 1px solid #dce4ed; border-radius: 12px;
        }
        QLabel#featureTitle { font-size: 18pt; font-weight: 600; }
        QLabel#compactMetric { font-size: 14pt; font-weight: 600; }
        QLabel#controlCaption { font-size: 8pt; color: #637389; }
        QFrame#sequenceControls QComboBox {
            padding: 5px 10px; min-height: 18px; font-size: 9pt;
        }
        QFrame#sequenceControls QPushButton { padding: 6px 12px; min-height: 18px; }
        QPushButton {
            background: #ffffff; border: 1px solid #cbd6e2; border-radius: 7px;
            padding: 8px 16px; min-height: 20px; font-weight: 600;
        }
        QPushButton:hover { background: #edf3f8; border-color: #a2b5c9; }
        QPushButton:pressed { background: #dce7f0; }
        QPushButton:disabled { background: #edf1f5; color: #98a4b3; border-color: #e0e6ed; }
        QPushButton#primary { background: #147d82; border-color: #147d82; color: white; }
        QPushButton#primary:hover { background: #106b70; }
        QPushButton#primary:disabled { background: #b5d0d1; border-color: #b5d0d1; color: #f4f8f8; }
        QComboBox {
            background: white; border: 1px solid #cbd6e2; border-radius: 7px;
            padding: 9px 12px; min-height: 22px; selection-background-color: #147d82;
        }
        QComboBox:focus { border: 1px solid #147d82; }
        QComboBox::drop-down { width: 26px; border: none; }
        QComboBox QAbstractItemView {
            background: white; color: #202f43; padding: 6px;
            selection-background-color: #dcefed; selection-color: #174e51;
        }
        QTabBar { background: #f3f6fa; border-bottom: 1px solid #dce4ed; }
        QTabBar::tab {
            padding: 12px 22px; margin-left: 5px; color: #637389;
            border-bottom: 3px solid transparent;
        }
        QTabBar::tab:selected { color: #147d82; border-bottom: 3px solid #147d82; font-weight: 600; }
        QTabBar::tab:hover { background: #e8eef5; }
        QStatusBar { background: #eaf0f6; color: #637389; padding: 3px 10px; font-size: 9pt; }
        QStatusBar::item { border: none; }
        QLabel#errorMessage { color: #a23642; background: #fbecef; padding: 12px; border-radius: 7px; }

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
    """ + 'QComboBox::down-arrow { image: url("' + arrow + '"); width: 12px; height: 8px; }')

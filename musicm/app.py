from __future__ import annotations

import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from .main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("MusicM")
    app.setStyle("Fusion")

    palette = QPalette()
    palette.setColor(QPalette.Window, QColor("#121417"))
    palette.setColor(QPalette.WindowText, QColor("#f3f5f7"))
    palette.setColor(QPalette.Base, QColor("#1b1f24"))
    palette.setColor(QPalette.AlternateBase, QColor("#20252b"))
    palette.setColor(QPalette.ToolTipBase, QColor("#1b1f24"))
    palette.setColor(QPalette.ToolTipText, QColor("#f3f5f7"))
    palette.setColor(QPalette.Text, QColor("#e9edf2"))
    palette.setColor(QPalette.Button, QColor("#252a31"))
    palette.setColor(QPalette.ButtonText, QColor("#eef1f4"))
    palette.setColor(QPalette.Highlight, QColor("#d97c5e"))
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)

    app.setStyleSheet(
        """
        QWidget {
            font-family: "Microsoft YaHei UI";
            font-size: 13px;
        }
        QGroupBox {
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 12px;
            margin-top: 10px;
            padding-top: 10px;
            background: rgba(255, 255, 255, 0.02);
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 12px;
            padding: 0 4px 0 4px;
            color: #f4e0c8;
        }
        QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QTableWidget {
            background: #171b20;
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 8px;
            padding: 6px 8px;
        }
        QPushButton {
            background: #2a3038;
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 8px;
            padding: 7px 12px;
        }
        QPushButton:hover {
            background: #353d47;
        }
        QPushButton:pressed {
            background: #242a31;
        }
        QTabWidget::pane {
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 10px;
            top: -1px;
        }
        QTabBar::tab {
            background: #242a31;
            padding: 8px 14px;
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
            margin-right: 4px;
        }
        QTabBar::tab:selected {
            background: #343c46;
            color: #ffffff;
        }
        QHeaderView::section {
            background: #222830;
            border: none;
            padding: 6px;
        }
        QSlider::groove:horizontal {
            height: 8px;
            background: rgba(255, 255, 255, 0.1);
            border-radius: 4px;
        }
        QSlider::handle:horizontal {
            width: 16px;
            margin: -4px 0;
            background: #f2b179;
            border-radius: 8px;
        }
        """
    )

    window = MainWindow()
    window.show()
    return app.exec()

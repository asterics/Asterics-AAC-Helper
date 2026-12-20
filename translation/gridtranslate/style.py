"""Colours and style sheet."""
from PySide6.QtGui import QColor, QPalette

ACCENT, TEXT, MUTED, BORDER = "#1f6f78", "#1d2b33", "#5b6b75", "#d5dde1"
GREEN, AMBER, RED = "#21794a", "#95600a", "#b3372b"

STYLE = f"""
* {{ font-size: 10.5pt; }}
QMainWindow, #page {{ background: #eff3f4; }}
#header {{ background: {ACCENT}; }}
#header QLabel {{ color: white; }}
#appTitle {{ font-size: 15pt; font-weight: 600; }}
#header QPushButton {{ background: transparent; color: white; border: 1px solid transparent; }}
#header QPushButton:hover {{ background: #2d818a; }}
#header QPushButton:checked {{ background: #175860; border-color: #5fa3aa; }}
#header QPushButton:disabled {{ color: #8fbcc1; }}
#card {{ background: white; border: 1px solid {BORDER}; border-radius: 8px; }}
#heading {{ font-size: 12.5pt; font-weight: 600; }}
#bigHeading {{ font-size: 19pt; font-weight: 600; }}
#muted {{ color: {MUTED}; }}
#good {{ color: {GREEN}; }} #warn {{ color: {AMBER}; }} #bad {{ color: {RED}; }}
#notice {{ background: #fff6e0; border: 1px solid #ecd08f; border-radius: 6px; }}
#dropArea {{ background: white; border: 2px dashed #9fb6bb; border-radius: 12px; }}
QPushButton {{ padding: 6px 14px; border-radius: 6px; border: 1px solid #b9c6cb; background: white; color: {TEXT}; }}
QPushButton:hover {{ background: #eaf1f2; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton:disabled {{ color: #9aa7ae; background: #f3f5f6; border-color: #dde3e6; }}
QPushButton#link {{ padding: 0 4px; border: none; background: transparent; color: {ACCENT}; }}
QPushButton#link:hover {{ text-decoration: underline; background: transparent; }}
QPushButton#link:disabled {{ color: #9aa7ae; background: transparent; }}
#primary {{ background: {ACCENT}; color: white; border-color: {ACCENT}; font-weight: 600; padding: 9px 16px; }}
#primary:hover {{ background: #2d818a; }}
#primary:disabled {{ background: #b5cccf; border-color: #b5cccf; color: white; }}
QTableView, QTableWidget, QListWidget {{ border: 1px solid {BORDER}; border-radius: 4px; background: white; gridline-color: #e8edef; }}
QLineEdit {{ padding: 4px; }}
QHeaderView::section {{ background: #f3f6f7; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 6px; }}
QProgressBar {{ border: none; border-radius: 5px; background: #dfe7e9; text-align: center; min-height: 16px; max-height: 16px; font-size: 8.5pt; }}
QProgressBar::chunk {{ background: #8cc3c9; border-radius: 5px; }}
"""


def palette():
    p = QPalette()
    for role, color in {
        QPalette.Window: "#ffffff", QPalette.WindowText: TEXT, QPalette.Base: "#ffffff",
        QPalette.AlternateBase: "#f6f9f9", QPalette.Text: TEXT, QPalette.Button: "#f3f6f7",
        QPalette.ButtonText: TEXT, QPalette.Highlight: ACCENT, QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase: "#ffffff", QPalette.ToolTipText: TEXT, QPalette.PlaceholderText: "#7d8b93",
        QPalette.Link: ACCENT,
    }.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor("#9aa7ae"))
    return p

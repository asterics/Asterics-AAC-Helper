"""Small building blocks for the pages."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


def label(text="", name="", wrap=False):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    if wrap:
        widget.setWordWrap(True)
    return widget


def set_state(widget, name, text=None):
    """Changes the colour (object name) and the text of a label."""
    if text is not None:
        widget.setText(text)
    widget.setObjectName(name)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def button(text, slot, primary=False, tip=""):
    widget = QPushButton(text)
    widget.clicked.connect(lambda: slot())
    if primary:
        widget.setObjectName("primary")
    if tip:
        widget.setToolTip(tip)
    return widget


def select_row(title, on_all, on_none):
    """A heading for a list of check boxes with "All" and "None" links on the right."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(label(title))
    layout.addStretch()
    row.buttons = []
    for text, slot, tip in (("Select all", on_all, "Tick every language"),
                            ("Select none", on_none, "Untick every language")):
        link = button(text, slot, tip=tip)
        link.setObjectName("link")
        link.setCursor(Qt.PointingHandCursor)
        layout.addWidget(link)
        row.buttons.append(link)
    return row


def card(title=""):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(8)
    if title:
        layout.addWidget(label(title, "heading"))
    return frame, layout


class SearchCombo(QComboBox):
    """A combo box whose entries can be searched by typing any part of them."""

    def __init__(self, placeholder=""):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.completer().setFilterMode(Qt.MatchContains)
        self.lineEdit().setPlaceholderText(placeholder)
        self.setMinimumContentsLength(12)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)

    def wheelEvent(self, event):
        event.ignore()  # scrolling the page must not change the selection

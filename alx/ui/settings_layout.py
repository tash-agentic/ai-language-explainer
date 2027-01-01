"""Shared layout for narrow Kioku windows and desktop Anki."""

from aqt.qt import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton,
    QPainter, QPen, QScrollArea, QScroller, QSizePolicy, QTabWidget, QVBoxLayout, QWidget, Qt,
)
from aqt.utils import qconnect


def heading(title):
    label = QLabel(title)
    label.setObjectName("section")
    label.setWordWrap(True)
    return label


def hint(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName("hint")
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class WrappingCheckBox(QCheckBox):
    """Qt checkboxes do not wrap long captions on narrow screens."""

    def __init__(self, caption):
        super().__init__(caption)
        self.caption = caption
        self.setAccessibleName(caption)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        metrics = self.fontMetrics()
        lines = [""]
        for word in self.caption.split():
            candidate = (lines[-1] + " " + word).strip()
            if lines[-1] and metrics.horizontalAdvance(candidate) > self.width() - 36:
                lines.append(word)
            else:
                lines[-1] = candidate
        self.setText("\n".join(lines))


class ChoiceBox(QComboBox):
    """Keep the drop-down affordance visible when a host theme omits the arrow."""

    def showPopup(self):
        # Prevent long note names or fetched IDs from widening the pop-up.
        super().showPopup()
        popup = self.view().window()
        if popup != self.window() and popup.width() > self.width():
            popup.resize(self.width(), popup.height())
            popup.move(self.mapToGlobal(self.rect().topLeft()).x(), popup.y())

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().text().color(), 1.6))
        x = 15 if self.isRightToLeft() else self.width() - 15
        y = self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


def choice(label):
    combo = ChoiceBox()
    combo.setAccessibleName(label)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    combo.view().setTextElideMode(Qt.TextElideMode.ElideRight)
    return combo


def form_layout():
    form = QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setVerticalSpacing(8)
    return form


class SettingsTabs(QTabWidget):
    """Keep navigation and actions in place while each section scrolls vertically."""

    def __init__(self):
        super().__init__()
        self.names = []
        self.setUsesScrollButtons(True)
        self.setDocumentMode(True)
        self.tabBar().setExpanding(True)
        self.setElideMode(Qt.TextElideMode.ElideNone)

    def add_page(self, page, title, short):
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        QScroller.grabGesture(scroll.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        page.layout().setContentsMargins(6, 12, 6, 12)
        page.layout().setSpacing(10)
        self.names.append((title, short))
        index = self.addTab(scroll, title)
        self.setTabToolTip(index, title.replace("&&", "&"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < max(570, self.fontMetrics().averageCharWidth() * 78)
        for i, (title, short) in enumerate(self.names):
            self.setTabText(i, short if compact else title)


class VoicePicker(QWidget):
    """Give long speaker/style pairs the full width, with actions underneath."""

    def __init__(self, preview, select):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.voices = choice("Speaker and style")
        layout.addWidget(self.voices)
        self.current = hint("")
        self.current.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.current)
        buttons = QHBoxLayout()
        play = QPushButton("Preview")
        use = QPushButton("Set default")
        buttons.addWidget(play)
        buttons.addWidget(use)
        layout.addLayout(buttons)
        qconnect(play.clicked, lambda: preview(self.voices.currentData()))
        qconnect(use.clicked, lambda: select(self.voices.currentData()))
        self.hide()

    def populate(self, rows, selected):
        self.voices.clear()
        for speaker, style, style_id in rows:
            if style_id is not None:
                self.voices.addItem(f"{speaker} · {style}", style_id)
        self.setVisible(self.voices.count() > 0)
        self.show_default(selected)

    def show_default(self, selected):
        index = self.voices.findData(selected) if selected is not None else -1
        if index >= 0:
            self.voices.setCurrentIndex(index)
            self.current.setText("Default · " + self.voices.currentText())
        else:
            self.current.setText("Choose a voice to preview or set as default.")


def apply_style(dialog):
    # Use the host theme for controls and choose readable secondary text in both modes.
    dark = dialog.palette().window().color().lightness() < 128
    muted, accent = ("#BAC4D3", "#94B9FF") if dark else ("#4C5C73", "#204FAE")
    dialog.setObjectName("explainerSettings")
    sheet = """
        QDialog#explainerSettings { background: palette(window); }
        QLabel#section { font-weight: 600; padding-top: 4px; }
        QLabel#title { font-weight: 600; }
        QLabel#hint, QLabel#version { color: MUTED; }
        QTabWidget::pane { border: none; }
        QTabBar::tab {
            background: transparent; color: palette(window-text);
            padding: 10px 5px; border-bottom: 2px solid palette(mid);
        }
        QTabBar::tab:selected { border-color: ACCENT; color: ACCENT; font-weight: 600; }
        QScrollArea, QScrollArea > QWidget > QWidget { background: palette(window); }
        QComboBox, QLineEdit, QTextEdit {
            border: 1px solid palette(mid); border-radius: 6px; padding: 4px 6px;
            background: palette(base); color: palette(text);
        }
        QComboBox, QLineEdit { min-height: 28px; }
        QComboBox::drop-down { width: 28px; border: none; }
        QComboBox::down-arrow { image: none; }
        QComboBox:editable QLineEdit { border: none; padding: 0; min-height: 0; }
        QComboBox:focus, QLineEdit:focus, QTextEdit:focus { border-color: palette(highlight); }
        QComboBox QAbstractItemView::item { min-height: 32px; }
        QCheckBox { spacing: 8px; min-height: 32px; }
        QPushButton {
            min-height: 32px; border: 1px solid palette(mid); border-radius: 7px;
            padding: 3px 8px; background: palette(button); color: palette(button-text);
        }
        QPushButton:pressed { background: palette(mid); }
        QPushButton#delete:enabled { color: DANGER; }
        QPushButton:disabled { color: palette(mid); }
        QPushButton#save { background: #2458BD; border-color: #2458BD; color: white; font-weight: 600; }
        QPushButton#save:pressed { background: #173F8B; }
    """
    dialog.setStyleSheet(sheet.replace("MUTED", muted).replace("ACCENT", accent)
                         .replace("DANGER", "#FF9D9D" if dark else "#AD293D"))
    for label in dialog.findChildren(QLabel):
        if label.objectName() in ("title", "section"):
            font = label.font()
            font.setPointSizeF(max(10, dialog.font().pointSizeF()) + (3 if label.objectName() == "title" else 1))
            label.setFont(font)

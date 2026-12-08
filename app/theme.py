"""Theming for the desktop UI.

Two complete looks - a deep purple "dark" and a soft lavender "light" - built
from one set of tokens so every control, menu and dialog stays readable. The
theme is applied application-wide and can be switched while the window is open.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from string import Template

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

DARK = {
    "bg": "#08070F",
    "bg2": "#0D0B1E",
    "sidebar": "#0F0D20",
    "card": "#15122B",
    "card2": "#1B1737",
    "input": "#100E24",
    "line": "#2A2350",
    "hover": "#221C45",
    "text": "#F4F2FF",
    "muted": "#A49CCF",
    "faint": "#756DA3",
    "accent": "#7C5CFF",
    "accent2": "#B44CF0",
    "accent_soft": "#2A2258",
    "glass": "rgba(255, 255, 255, 0.06)",
    "danger": "#FF6B8A",
    "success": "#3EE08F",
    "warn": "#FFB55C",
    "shadow": "rgba(0, 0, 0, 0.55)",
    "switch_off": "#332B60",
    "is_dark": "1",
}

LIGHT = {
    "bg": "#F1EFFB",
    "bg2": "#E7E3F7",
    "sidebar": "#FBFAFF",
    "card": "#FFFFFF",
    "card2": "#F6F3FF",
    "input": "#FFFFFF",
    "line": "#E3DEF6",
    "hover": "#EFE9FF",
    "text": "#151234",
    "muted": "#615B87",
    "faint": "#8C86AC",
    "accent": "#6D4AFF",
    "accent2": "#A13BE0",
    "accent_soft": "#EDE7FF",
    "glass": "rgba(20, 16, 50, 0.05)",
    "danger": "#D92D58",
    "success": "#0E9F6E",
    "warn": "#B4690E",
    "shadow": "rgba(40, 24, 90, 0.16)",
    "switch_off": "#CFC7EA",
    "is_dark": "0",
}

THEMES = {"dark": DARK, "light": LIGHT}

# Accent palettes: (primary, secondary). The rest of the palette is unchanged,
# so switching accent recolours every gradient, focus ring and selection.
ACCENTS = {
    "violet": ("#7C5CFF", "#B44CF0"),
    "blue": ("#2E7DFF", "#22B8F0"),
    "emerald": ("#12B886", "#2FD3A0"),
    "pink": ("#E6459B", "#FF6FB0"),
    "amber": ("#E0891E", "#F4B53F"),
}

ACCENT_LABELS = {
    "violet": "Violet",
    "blue": "Ocean blue",
    "emerald": "Emerald",
    "pink": "Pink",
    "amber": "Amber",
}


def tokens(theme: str | None = None) -> dict:
    """Return the colour tokens for ``theme`` (defaults to the active one)."""
    if theme is None:
        app = QApplication.instance()
        theme = app.property("ytdl_theme") if app else None
    data = dict(THEMES.get(str(theme or "dark"), DARK))
    app = QApplication.instance()
    accent = str(app.property("ytdl_accent") or "violet") if app else "violet"
    primary, secondary = ACCENTS.get(accent, ACCENTS["violet"])
    data["accent"] = primary
    data["accent2"] = secondary
    return data


def current_theme() -> str:
    app = QApplication.instance()
    value = app.property("ytdl_theme") if app else None
    return str(value or "dark")


_CHEVRON = """<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>"""


def _asset_dir() -> Path:
    path = Path(tempfile.gettempdir()) / "ytdl-ui"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _chevron_url(color: str) -> str:
    """Write the combo-box arrow once and return a QSS url() for it."""
    path = _asset_dir() / f"chevron-{color.lstrip('#')}.svg"
    if not path.exists():
        path.write_text(_CHEVRON.format(color=color), encoding="utf-8")
    return path.as_posix()


_QSS = Template(
    """
* { outline: none; }

QWidget {
    font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", sans-serif;
    font-size: 10pt;
    color: $text;
}

QMainWindow, QDialog { background: $bg; }
QMessageBox { background: $card; }
QMessageBox QLabel { color: $text; background: transparent; }
QMessageBox QLabel#qt_msgbox_informativelabel { color: $muted; font-size: 9pt; }
QMessageBox QPushButton { min-width: 84px; }

#Root { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 $bg2, stop:1 $bg); }
#Sidebar { background: $sidebar; border-right: 1px solid $line; }
#Page, #PageInner, #PageHost { background: transparent; }
#Wordmark { font-size: 11.5pt; font-weight: 800; letter-spacing: -0.2px; }
#BrandTag { color: $muted; font-size: 8.5pt; }
#VersionLabel { color: $faint; font-size: 8.5pt; }
#StatusLabel { color: $muted; font-size: 8.5pt; }

QScrollArea { background: transparent; border: 0; }
QScrollArea > QWidget > QWidget { background: transparent; }
QAbstractScrollArea::corner { background: transparent; }

#Card {
    background: $card;
    border: 1px solid $line;
    border-radius: 18px;
}
#CardAlt {
    background: $card2;
    border: 1px solid $line;
    border-radius: 16px;
}
#RowCard {
    background: $card2;
    border: 1px solid $line;
    border-radius: 14px;
}
#RowCard:hover { border-color: $accent; }
#Divider { background: $line; border: 0; }

#H1 { font-size: 24pt; font-weight: 800; letter-spacing: -0.8px; }
#H2 { font-size: 17pt; font-weight: 800; letter-spacing: -0.3px; }
#PageTitle { font-size: 19pt; font-weight: 800; letter-spacing: -0.4px; }
#PageSubtitle { color: $muted; font-size: 9.5pt; }
#SectionLabel {
    color: $muted;
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 1.1px;
}
#RowTitle { font-weight: 700; font-size: 10.5pt; }
#RowMeta { color: $muted; font-size: 8.5pt; }
#Muted { color: $muted; }
#Hint { color: $muted; font-size: 9pt; }
#HintError { color: $danger; font-size: 9pt; }
#HintOk { color: $success; font-size: 9pt; }
#Current { font-weight: 700; font-size: 10pt; }
#Percent { color: $accent; font-weight: 800; font-size: 11pt; }
#Pill {
    color: $muted;
    background: $glass;
    border: 1px solid $line;
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}
#PillOk {
    color: $success;
    background: $glass;
    border: 1px solid $line;
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}
#PillBad {
    color: $danger;
    background: $glass;
    border: 1px solid $line;
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}
#DialogGlyph { color: $accent; }

QLineEdit {
    background: $input;
    border: 1px solid $line;
    border-radius: 12px;
    padding: 11px 13px;
    min-height: 22px;
    color: $text;
    selection-background-color: $accent;
    selection-color: #FFFFFF;
}
QLineEdit:hover { border-color: $faint; }
QLineEdit:focus { border-color: $accent; background: $card; }
QLineEdit:disabled { color: $faint; background: $card; }

QComboBox {
    background: $input;
    border: 1px solid $line;
    border-radius: 11px;
    padding: 7px 12px;
    min-height: 20px;
    color: $text;
}
QComboBox:hover { border-color: $faint; }
QComboBox:focus { border-color: $accent; }
QComboBox:disabled { color: $faint; background: $card; }
QComboBox::drop-down { border: 0; width: 26px; }
QComboBox::down-arrow { image: url($chevron); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    border: 1px solid $line;
    border-radius: 12px;
    background: $card2;
    color: $text;
    selection-background-color: $accent;
    selection-color: #FFFFFF;
    padding: 5px;
    outline: 0;
}

QSpinBox {
    background: $input;
    border: 1px solid $line;
    border-radius: 11px;
    padding: 6px 10px;
    min-height: 20px;
    color: $text;
    selection-background-color: $accent;
    selection-color: #FFFFFF;
}
QSpinBox:hover { border-color: $faint; }
QSpinBox:focus { border-color: $accent; }
QSpinBox:disabled { color: $faint; background: $card; }
QSpinBox::up-button, QSpinBox::down-button {
    width: 16px;
    border: 0;
    background: transparent;
}

QPushButton {
    background: $card2;
    border: 1px solid $line;
    border-radius: 11px;
    padding: 9px 15px;
    color: $text;
}
QPushButton:hover { background: $hover; border-color: $accent; }
QPushButton:pressed { background: $card; }
QPushButton:disabled { color: $faint; background: $card; border-color: $line; }

QPushButton#Primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 $accent, stop:0.55 $accent, stop:1 $accent2);
    border: 0;
    border-radius: 12px;
    color: #FFFFFF;
    font-weight: 700;
    padding: 12px 24px;
}
QPushButton#Primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #8E72FF, stop:0.55 #8A63FF, stop:1 #C25CFA);
}
QPushButton#Primary:pressed { background: $accent; }
QPushButton#Primary:disabled { background: $line; color: $faint; }

QPushButton#Soft {
    background: $accent_soft;
    border: 1px solid transparent;
    color: $accent;
    font-weight: 600;
}
QPushButton#Soft:hover { background: $hover; border-color: $accent; }

QPushButton#Link {
    background: transparent;
    border: 0;
    color: $accent;
    padding: 4px 6px;
    font-weight: 600;
}
QPushButton#Link:hover { color: $accent2; }

QPushButton#Icon {
    background: $glass;
    border: 1px solid $line;
    border-radius: 10px;
    padding: 0;
}
QPushButton#Icon:hover { background: $hover; border-color: $accent; }

QPushButton#Seg {
    background: transparent;
    border: 0;
    border-radius: 9px;
    padding: 8px 18px;
    color: $muted;
    font-weight: 600;
}
QPushButton#Seg:hover { color: $text; }
QPushButton#Seg:checked { background: $accent; color: #FFFFFF; }
QPushButton#Seg:checked:hover { background: $accent; }
QPushButton#Seg:disabled { color: $faint; }

#SegWrap {
    background: $input;
    border: 1px solid $line;
    border-radius: 12px;
}

QProgressBar {
    border: 0;
    background: $line;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $accent, stop:1 $accent2);
    border-radius: 4px;
}

QTableWidget {
    background: $card2;
    border: 1px solid $line;
    border-radius: 12px;
    gridline-color: transparent;
    selection-background-color: $accent_soft;
    selection-color: $text;
    outline: 0;
    alternate-background-color: $card;
}
QTableWidget::item { padding: 5px 6px; border-bottom: 1px solid $line; }
QHeaderView::section {
    background: $card2;
    border: 0;
    border-bottom: 1px solid $line;
    padding: 7px 6px;
    color: $muted;
    font-weight: 700;
    font-size: 8.5pt;
}
QTableCornerButton::section { background: $card2; border: 0; }

QCheckBox { color: $muted; spacing: 9px; }
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid $faint;
    background: $input;
}
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }

QPlainTextEdit {
    background: $input;
    color: $muted;
    border: 1px solid $line;
    border-radius: 12px;
    padding: 10px;
    selection-background-color: $accent;
    font-family: "Cascadia Mono", Consolas, monospace;
    font-size: 8.5pt;
}

QMenuBar { background: transparent; color: $muted; }
QMenuBar::item { background: transparent; padding: 5px 9px; border-radius: 7px; }
QMenuBar::item:selected { background: $hover; color: $text; }
QMenu {
    background: $card2;
    border: 1px solid $line;
    border-radius: 12px;
    padding: 6px;
    color: $text;
}
QMenu::item { padding: 7px 26px 7px 18px; border-radius: 7px; }
QMenu::item:selected { background: $accent; color: #FFFFFF; }
QMenu::separator { height: 1px; background: $line; margin: 6px 10px; }

QToolTip {
    background: $card2;
    color: $text;
    border: 1px solid $accent;
    border-radius: 7px;
    padding: 6px 9px;
}

QStatusBar { background: transparent; color: $muted; }
QStatusBar::item { border: 0; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $line; border-radius: 5px; min-height: 26px; }
QScrollBar::handle:vertical:hover { background: $faint; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $line; border-radius: 5px; min-width: 26px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

#DlgHeadline { font-size: 13pt; font-weight: 800; color: $text; }
#DlgMessage { color: $muted; }
#DlgHint { color: $faint; font-size: 9pt; }
QPushButton#DlgOk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $accent, stop:1 $accent2);
    color: #FFFFFF;
    border: 0;
    border-radius: 10px;
    padding: 9px 24px;
    font-weight: 700;
}
QPushButton#DlgOk:hover { background: $accent; }
"""
)


def stylesheet(theme: str | None = None) -> str:
    """Return the full QSS for ``theme`` with the colour tokens substituted."""
    data = dict(tokens(theme))
    data["chevron"] = _chevron_url(data["muted"])
    return _QSS.substitute(data)


def build_palette(theme: str | None = None) -> QPalette:
    """A palette that matches the stylesheet, so unstyled parts follow it."""
    data = tokens(theme)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(data["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(data["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(data["input"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(data["card2"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(data["card2"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(data["text"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(data["text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(data["faint"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(data["card2"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(data["text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(data["danger"]))
    palette.setColor(QPalette.ColorRole.Link, QColor(data["accent"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(data["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    muted = QColor(data["faint"])
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.PlaceholderText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, muted)
    return palette


def apply_theme(app: QApplication, theme: str | None = None,
                accent: str | None = None) -> str:
    """Apply ``theme`` application-wide and remember it for painted widgets."""
    name = str(theme or app.property("ytdl_theme") or "dark")
    if name not in THEMES:
        name = "dark"
    accent_name = str(accent or app.property("ytdl_accent") or "violet")
    if accent_name not in ACCENTS:
        accent_name = "violet"
    app.setStyle("Fusion")
    app.setProperty("ytdl_theme", name)
    app.setProperty("ytdl_accent", accent_name)
    app.setPalette(build_palette(name))
    app.setStyleSheet(stylesheet(name))
    return name


def play_logo(size: int = 40, radius: float = 0.3) -> QPixmap:
    """The app mark: a red-to-violet rounded tile with a white play glyph."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = pm.rect().adjusted(0, 0, -1, -1)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FF2D55"))
    p.drawRoundedRect(rect, size * radius, size * radius)
    p.setBrush(QColor("#C81E8C"))
    p.drawRoundedRect(rect.adjusted(0, size * 0.45, 0, 0), size * radius, size * radius)
    p.setBrush(QColor("#FF2D55"))
    p.drawRoundedRect(rect.adjusted(0, 0, 0, -size * 0.38), size * radius, size * radius)
    p.setBrush(QColor("#FFFFFF"))
    w = size * 0.34
    h = size * 0.40
    cx = size / 2
    cy = size / 2
    from PySide6.QtGui import QPolygonF

    p.drawPolygon(
        QPolygonF(
            [
                QPointF(cx - w / 2 + size * 0.03, cy - h / 2),
                QPointF(cx - w / 2 + size * 0.03, cy + h / 2),
                QPointF(cx + w / 2 + size * 0.05, cy),
            ]
        )
    )
    p.end()
    return pm


def play_logo_icon(size: int = 64) -> QIcon:
    return QIcon(play_logo(size))


def chevron_icon(color: str, size: int = 14) -> QIcon:
    """A small down-chevron icon drawn in ``color``."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidthF(1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPolyline(
        [
            QPointF(size * 0.22, size * 0.38),
            QPointF(size * 0.5, size * 0.66),
            QPointF(size * 0.78, size * 0.38),
        ]
    )
    p.end()
    return QIcon(pm)

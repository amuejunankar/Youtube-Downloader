"""Reusable, hand-painted building blocks for the redesigned desktop UI."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .icons import draw_icon, icon
from .theme import current_theme, play_logo, tokens


def _c(value: str) -> QColor:
    """A token colour: hex, or the CSS rgba() form used for glass and shadows.

    QColor does not understand rgba(), and an unparsed colour comes out opaque
    black, which painted black pills behind dark text.
    """
    text = str(value).strip()
    if text.lower().startswith(("rgba(", "rgb(")) and text.endswith(")"):
        parts = [p.strip() for p in text[text.index("(") + 1:-1].split(",")]
        try:
            r, g, b = (max(0, min(255, int(round(float(p))))) for p in parts[:3])
            a = float(parts[3]) if len(parts) > 3 else 1.0
            return QColor(r, g, b, max(0, min(255, round(a * 255))))
        except (ValueError, IndexError):
            pass
    return QColor(text)


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def stagger_reveal(widgets: List[QWidget], delay: int = 40, duration: int = 260) -> None:
    """Fade a list of widgets in one after another for a smooth entrance."""
    for index, widget in enumerate(widgets):
        try:
            if widget.graphicsEffect() is not None:
                # A widget that already paints its own effect (a hover shadow)
                # would lose it here, so leave those to animate themselves.
                continue
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(0.0)
            widget.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", widget)
            anim.setDuration(duration)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

            def _clear(w=widget) -> None:
                try:
                    w.setGraphicsEffect(None)
                except RuntimeError:
                    pass

            anim.finished.connect(_clear)
            widget._reveal_anim = anim  # keep the animation alive

            def _start(a=anim) -> None:
                try:
                    a.start()
                except RuntimeError:
                    pass

            QTimer.singleShot(index * delay, _start)
        except Exception:
            continue


class Toast(QFrame):
    """A transient notification that slides in from the right and fades away."""

    def __init__(self, parent: QWidget, text: str, kind: str = "info") -> None:
        super().__init__(parent)
        self._kind = kind
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        lay.setSpacing(10)
        dot = QLabel("\u25cf")
        dot.setStyleSheet(f"color:{self._color()}; font-size:12pt;")
        lay.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setMaximumWidth(360)
        label.setStyleSheet(f"color:{tokens()['text']}; font-weight:600;")
        lay.addWidget(label, 1)
        self.adjustSize()

    def _color(self) -> str:
        data = tokens()
        return {"ok": data["success"], "bad": data["danger"]}.get(
            self._kind, data["accent"]
        )

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        data = tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        painter.setPen(QPen(_c(self._color()), 1.2))
        painter.setBrush(_c(data["card2"]))
        painter.drawRoundedRect(rect, 12, 12)
        painter.end()

    def show_toast(self, animate: bool = True) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.setFixedWidth(min(max(self.sizeHint().width(), 240), 420))
        self.adjustSize()
        margin = 18
        end_x = max(0, parent.width() - self.width() - margin)
        end_y = margin
        self.move(end_x + (150 if animate else 0), end_y)
        self.raise_()
        self.show()
        if not animate:
            QTimer.singleShot(3200, self.close)
            return
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(0.0)
        self.setGraphicsEffect(effect)
        group = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(220)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        slide = QPropertyAnimation(self, b"pos", self)
        slide.setDuration(260)
        slide.setStartValue(QPoint(end_x + 150, end_y))
        slide.setEndValue(QPoint(end_x, end_y))
        slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        group.addAnimation(fade)
        group.addAnimation(slide)
        group.start()
        self._group = group
        QTimer.singleShot(3000, self._dismiss)

    def _dismiss(self) -> None:
        effect = self.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            self.close()
            return
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(220)
        fade.setStartValue(effect.opacity())
        fade.setEndValue(0.0)
        fade.setEasingCurve(QEasingCurve.Type.InCubic)
        fade.finished.connect(self.deleteLater)
        fade.start()
        self._fade = fade


class SmoothScrollArea(QScrollArea):
    """A scroll area that eases wheel scrolling instead of jumping."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._anim = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        app = QApplication.instance()
        if app is not None and app.property("ytdl_reduce_motion"):
            super().wheelEvent(event)
            return
        bar = self.verticalScrollBar()
        delta = event.angleDelta().y()
        if bar.maximum() <= bar.minimum() or delta == 0:
            super().wheelEvent(event)
            return
        target = max(bar.minimum(), min(bar.maximum(), bar.value() - delta))
        self._anim.stop()
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(target)
        self._anim.start()
        event.accept()


class LogoBadge(QLabel):
    """The round-cornered play mark used in the sidebar and the hero."""

    def __init__(self, size: int = 40, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setPixmap(play_logo(size))
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)


class Wordmark(QWidget):
    """Two-line brand lockup: bold "YouTube", muted "Downloader"."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        top = QLabel("YouTube")
        top.setObjectName("Wordmark")
        bottom = QLabel("Downloader")
        bottom.setObjectName("BrandTag")
        lay.addWidget(top)
        lay.addWidget(bottom)


class IconButton(QPushButton):
    """A square icon-only button that paints its glyph in the theme colour."""

    def __init__(
        self,
        icon_name: str,
        tooltip: str = "",
        size: int = 34,
        glyph: int = 17,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._name = icon_name
        self._glyph = glyph
        self.setObjectName("Icon")
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        painter = QPainter(self)
        color = _c(tokens()["text"] if self.isEnabled() else tokens()["faint"])
        if self.underMouse() and self.isEnabled():
            color = _c(tokens()["accent"])
        pad = (self.width() - self._glyph) / 2
        draw_icon(painter, self._name, QRectF(pad, pad, self._glyph, self._glyph), color, 1.7)
        painter.end()


class NavButton(QAbstractButton):
    """Sidebar entry: icon, label, and an animated gradient selection pill."""

    def __init__(self, icon_name: str, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self.setText(text)
        self._glow = 0.0
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        font = self.font()
        font.setPointSizeF(10.0)
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)

        self._anim = QPropertyAnimation(self, b"glow", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def get_glow(self) -> float:
        return self._glow

    def set_glow(self, value: float) -> None:
        self._glow = max(0.0, min(1.0, float(value)))
        self.update()

    glow = Property(float, get_glow, set_glow)

    def set_active(self, active: bool) -> None:
        target = 1.0 if active else 0.0
        if self.isChecked() == active and abs(self._glow - target) < 0.01:
            return
        self.setChecked(active)
        self._anim.stop()
        self._anim.setStartValue(self._glow)
        self._anim.setEndValue(target)
        self._anim.start()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(200, 44)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        data = tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._glow > 0.01:
            grad = QLinearGradient(rect.topLeft(), rect.topRight())
            accent = _c(data["accent"])
            accent2 = _c(data["accent2"])
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(),
                                        int(255 * min(1.0, self._glow))))
            grad.setColorAt(1.0, QColor(accent2.red(), accent2.green(), accent2.blue(),
                                        int(230 * min(1.0, self._glow))))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(rect, 11, 11)
        elif self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c(data["glass"]))
            painter.drawRoundedRect(rect, 11, 11)

        active = self._glow > 0.5
        base = _c(data["muted"])
        if active:
            base = QColor("#FFFFFF")
        elif self.underMouse():
            base = _c(data["text"])
        glyph_color = _mix(_c(data["muted"]), base, max(self._glow, 0.6 if self.underMouse() else 0.0))

        draw_icon(painter, self._icon_name, QRectF(14, (self.height() - 18) / 2, 18, 18),
                  glyph_color, 1.7)

        painter.setPen(base)
        painter.setFont(self.font())
        painter.drawText(
            QRectF(46, 0, self.width() - 56, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )
        painter.end()


class ToggleSwitch(QAbstractButton):
    """A modern sliding switch with an animated knob."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)

    def get_knob(self) -> float:
        return self._pos

    def set_knob(self, value: float) -> None:
        self._pos = max(0.0, min(1.0, float(value)))
        self.update()

    knob = Property(float, get_knob, set_knob)

    def _slide(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def set_checked_silently(self, checked: bool) -> None:
        blocked = self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(blocked)
        self._pos = 1.0 if checked else 0.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        data = tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QRectF(0.5, 3.5, self.width() - 1, self.height() - 7)
        off = _c(data.get("switch_off") or data["line"])
        on = _c(data["accent"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_mix(off, on, self._pos))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)

        knob_d = track.height() - 4
        x = track.x() + 2 + self._pos * (track.width() - knob_d - 4)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, track.y() + 2, knob_d, knob_d))
        painter.end()


class GradientText(QWidget):
    """The hero headline: a white line above a violet-gradient line."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._lead = "Download YouTube Videos"
        self._accent = "Fast. Simple. Free."
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_lines(self, lead: str, accent: str) -> None:
        self._lead = lead
        self._accent = accent
        self.updateGeometry()
        self.update()

    def _font(self, big: bool) -> QFont:
        font = QFont(self.font())
        font.setPointSizeF(23.0 if big else 23.0)
        font.setWeight(QFont.Weight.Black)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.8)
        return font

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        font = self._font(True)
        fm = self.fontMetrics()
        width = max(
            QFont(font).pointSizeF() and 0 or 0,
            520,
        )
        metrics = self.fontMetrics()
        from PySide6.QtGui import QFontMetrics

        fm2 = QFontMetrics(font)
        width = max(fm2.horizontalAdvance(self._lead), fm2.horizontalAdvance(self._accent)) + 8
        height = (fm2.height() + 2) * 2 + 6
        return QSize(max(width, 380), height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(360, 92)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        data = tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = self._font(True)
        painter.setFont(font)
        from PySide6.QtGui import QFontMetrics

        fm = QFontMetrics(font)
        line_h = fm.height() + 2

        painter.setPen(_c(data["text"]))
        painter.drawText(QRectF(0, 0, self.width(), line_h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._lead)

        text_width = max(fm.horizontalAdvance(self._accent), 1)
        grad = QLinearGradient(0, 0, text_width, 0)
        grad.setColorAt(0.0, _c("#A78BFA"))
        grad.setColorAt(0.45, _c(data["accent"]))
        grad.setColorAt(1.0, QColor("#F472D0"))
        painter.setPen(QPen(grad, 1))
        painter.drawText(QRectF(0, line_h, self.width(), line_h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._accent)
        painter.end()


class HeroArt(QWidget):
    """Decorative gradient artwork shown beside the hero headline."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(190, 150)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        glow = QLinearGradient(0, 0, w, h)
        glow.setColorAt(0.0, QColor(124, 92, 255, 90))
        glow.setColorAt(0.55, QColor(180, 76, 240, 70))
        glow.setColorAt(1.0, QColor(255, 45, 120, 40))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(w * 0.10, h * 0.05, w * 0.80, h * 0.72))

        tile = QRectF(w * 0.28, h * 0.20, w * 0.44, h * 0.44)
        painter.setBrush(QColor("#FF2D55"))
        painter.drawRoundedRect(tile, 20, 20)
        painter.setBrush(QColor("#D11F9B"))
        painter.drawRoundedRect(QRectF(tile.x(), tile.center().y(), tile.width(), tile.height() / 2),
                                20, 20)

        painter.setBrush(QColor("#FFFFFF"))
        cx, cy = tile.center().x(), tile.center().y()
        painter.drawPolygon(
            [
                QPointF(cx - 12, cy - 16),
                QPointF(cx - 12, cy + 16),
                QPointF(cx + 18, cy),
            ]
        )

        ring = QPen(QColor(255, 255, 255, 60))
        ring.setWidthF(1.4)
        painter.setPen(ring)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(w * 0.04, h * 0.16, w * 0.92, h * 0.60))
        painter.end()


class Card(QFrame):
    """A rounded panel; ``elevated`` adds a soft shadow that deepens on hover."""

    def __init__(self, elevated: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._shadow = None
        if elevated:
            from PySide6.QtWidgets import QGraphicsDropShadowEffect

            self._shadow = QGraphicsDropShadowEffect(self)
            self._shadow.setBlurRadius(24)
            self._shadow.setOffset(0, 6)
            self._shadow.setColor(QColor(0, 0, 0, 60 if current_theme() == "dark" else 26))
            self.setGraphicsEffect(self._shadow)
            self._blur = QPropertyAnimation(self._shadow, b"blurRadius", self)
            self._blur.setDuration(220)
            self._blur.setEasingCurve(QEasingCurve.Type.OutCubic)

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._shadow is not None:
            self._blur.stop()
            self._blur.setStartValue(self._shadow.blurRadius())
            self._blur.setEndValue(38)
            self._blur.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._shadow is not None:
            self._blur.stop()
            self._blur.setStartValue(self._shadow.blurRadius())
            self._blur.setEndValue(24)
            self._blur.start()
        super().leaveEvent(event)


class Divider(QFrame):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Divider")
        self.setFixedHeight(1)


class SegmentedControl(QWidget):
    """A pill-shaped exclusive choice, e.g. MP4 / MP3 or Light / Dark / System."""

    changed = Signal(str)

    def __init__(self, options: List[tuple], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SegWrap")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        for key, label in options:
            btn = QPushButton(label)
            btn.setObjectName("Seg")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._group.addButton(btn)
            self._buttons[key] = btn
            btn.clicked.connect(lambda _=False, k=key: self._emit(k))
            lay.addWidget(btn)
        if options:
            self._buttons[options[0][0]].setChecked(True)

    def _emit(self, key: str) -> None:
        self.changed.emit(key)

    def value(self) -> str:
        for key, btn in self._buttons.items():
            if btn.isChecked():
                return key
        return next(iter(self._buttons), "")

    def set_value(self, key: str, silent: bool = False) -> None:
        btn = self._buttons.get(key)
        if btn is None:
            return
        if silent:
            blocked = self.blockSignals(True)
            btn.setChecked(True)
            self.blockSignals(blocked)
        else:
            btn.setChecked(True)

    def button(self, key: str) -> Optional[QPushButton]:
        return self._buttons.get(key)


class PageHeader(QWidget):
    """Title + subtitle on the left, optional controls on the right."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        right: Optional[QWidget] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("PageTitle")
        text.addWidget(self.title)
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("PageSubtitle")
        self.subtitle.setVisible(bool(subtitle))
        text.addWidget(self.subtitle)
        lay.addLayout(text, 1)
        if right is not None:
            lay.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)


class ThumbTile(QWidget):
    """A colourful rounded mini-thumbnail with a play glyph."""

    def __init__(self, title: str = "", width: int = 92, height: int = 56,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._title = title
        self.setFixedSize(width, height)

    def set_title(self, title: str) -> None:
        self._title = title
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        hue = (sum(ord(ch) for ch in (self._title or "video")) * 47) % 360
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor.fromHsv(hue, 165, 190))
        grad.setColorAt(1.0, QColor.fromHsv((hue + 55) % 360, 180, 120))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 10, 10)

        painter.setBrush(QColor(255, 255, 255, 220))
        cx, cy = rect.center().x(), rect.center().y()
        painter.drawPolygon(
            [QPointF(cx - 7, cy - 9), QPointF(cx - 7, cy + 9), QPointF(cx + 10, cy)]
        )
        painter.end()


class DownloadRow(QFrame):
    """One item in the Downloads page: progress, status and a stop button."""

    cancel_clicked = Signal()
    open_clicked = Signal()

    def __init__(self, title: str, meta: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RowCard")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)

        self.thumb = ThumbTile(title, 92, 56)
        lay.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("RowTitle")
        self.title_label.setWordWrap(False)
        self.meta_label = QLabel(meta)
        self.meta_label.setObjectName("RowMeta")
        info.addWidget(self.title_label)
        info.addWidget(self.meta_label)
        from PySide6.QtWidgets import QProgressBar

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        info.addWidget(self.bar)
        self.stats_label = QLabel("")
        self.stats_label.setObjectName("RowMeta")
        info.addWidget(self.stats_label)
        lay.addLayout(info, 1)

        right = QVBoxLayout()
        right.setSpacing(6)
        self.percent_label = QLabel("0%")
        self.percent_label.setObjectName("Percent")
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.percent_label)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        actions.addStretch(1)
        self.action = IconButton("close", "Cancel this download", 32, 15)
        self.action.clicked.connect(self._on_action)
        actions.addWidget(self.action)
        right.addLayout(actions)
        right.addStretch(1)
        lay.addLayout(right, 0)

        self._state = "queued"
        self._on_open = False
        self.file_path = ""

        # A soft shadow that lifts the row on hover. Zero blur at rest keeps
        # the list flat until the pointer is over it.
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(0)
        self._shadow.setOffset(0, 3)
        self._shadow.setColor(QColor(0, 0, 0, 70 if current_theme() == "dark" else 24))
        self.setGraphicsEffect(self._shadow)
        self._lift = QPropertyAnimation(self._shadow, b"blurRadius", self)
        self._lift.setDuration(200)
        self._lift.setEasingCurve(QEasingCurve.Type.OutCubic)

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._lift.stop()
        self._lift.setStartValue(self._shadow.blurRadius())
        self._lift.setEndValue(22)
        self._lift.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._lift.stop()
        self._lift.setStartValue(self._shadow.blurRadius())
        self._lift.setEndValue(0)
        self._lift.start()
        super().leaveEvent(event)

    def _on_action(self) -> None:
        if self._on_open:
            self.open_clicked.emit()
        else:
            self.cancel_clicked.emit()

    def set_progress(self, value: float, stats: str = "") -> None:
        self._state = "active"
        pct = max(0, min(1000, int(value * 1000)))
        from PySide6.QtCore import QPropertyAnimation
        from PySide6.QtCore import QEasingCurve as _Ease

        anim = getattr(self, "_bar_anim", None)
        if anim is None:
            anim = QPropertyAnimation(self.bar, b"value", self)
            anim.setDuration(240)
            anim.setEasingCurve(_Ease.Type.OutCubic)
            self._bar_anim = anim
        anim.stop()
        anim.setStartValue(self.bar.value())
        anim.setEndValue(pct)
        anim.start()
        self.percent_label.setText(f"{pct / 10:.0f}%")
        if stats:
            self.stats_label.setText(stats)
        self.action.setVisible(True)
        self.action._name = "close"
        self._on_open = False
        self.action.update()

    def set_status(self, text: str, kind: str = "ok", detail: str = "") -> None:
        self._state = kind
        self.percent_label.setText(text)
        self.percent_label.setObjectName("PillOk" if kind == "ok" else
                                         ("PillBad" if kind == "bad" else "Pill"))
        self.percent_label.style().unpolish(self.percent_label)
        self.percent_label.style().polish(self.percent_label)
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        if detail:
            self.stats_label.setText(detail)
        if kind == "ok":
            self.bar.setValue(1000)
            self.action._name = "play"
            self.action.setToolTip("Open the downloaded file")
            self._on_open = True
            self.action.update()
            self.action.setVisible(True)
        elif kind == "bad":
            self.action.setVisible(False)
        elif kind == "muted":
            self.action._name = "play" if self.file_path else "folder"
            self.action.setToolTip("Open the downloaded file" if self.file_path
                                   else "Open the download folder")
            self._on_open = True
            self.action.update()
            self.action.setVisible(True)
        else:
            self.action.setVisible(True)


class HistoryRow(QFrame):
    """One past download, with its size, quality and completion time."""

    open_file_clicked = Signal(str)
    open_folder_clicked = Signal(str)

    def __init__(self, entry: dict, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("RowCard")

        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(0)
        self._shadow.setOffset(0, 3)
        self._shadow.setColor(QColor(0, 0, 0, 70 if current_theme() == "dark" else 24))
        self.setGraphicsEffect(self._shadow)
        self._lift = QPropertyAnimation(self._shadow, b"blurRadius", self)
        self._lift.setDuration(200)
        self._lift.setEasingCurve(QEasingCurve.Type.OutCubic)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)

        title = entry.get("title") or "Untitled"
        lay.addWidget(ThumbTile(title, 92, 56), 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setSpacing(4)
        name = QLabel(title)
        name.setObjectName("RowTitle")
        info.addWidget(name)
        meta = QLabel(entry.get("meta") or "")
        meta.setObjectName("RowMeta")
        info.addWidget(meta)
        lay.addLayout(info, 1)

        status = QLabel("Downloaded")
        status.setObjectName("PillOk")
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(status, 0, Qt.AlignmentFlag.AlignVCenter)

        when = QLabel(entry.get("when") or "")
        when.setObjectName("RowMeta")
        when.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(when, 0)

        path = str(entry.get("path") or "")
        play_btn = IconButton("play", "Open the downloaded file", 32, 16)
        play_btn.clicked.connect(lambda: self.open_file_clicked.emit(path))
        lay.addWidget(play_btn, 0)

        folder_btn = IconButton("folder", "Open the folder", 32, 16)
        folder_btn.clicked.connect(lambda: self.open_folder_clicked.emit(path))
        lay.addWidget(folder_btn, 0)

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._lift.stop()
        self._lift.setStartValue(self._shadow.blurRadius())
        self._lift.setEndValue(22)
        self._lift.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._lift.stop()
        self._lift.setStartValue(self._shadow.blurRadius())
        self._lift.setEndValue(0)
        self._lift.start()
        super().leaveEvent(event)


class SearchInput(QLineEdit):
    def __init__(self, placeholder: str = "Search…", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.addAction(icon("search", tokens()["muted"], 16), QLineEdit.ActionPosition.LeadingPosition)
        self.setMinimumWidth(220)


class Pill(QLabel):
    def __init__(self, text: str, kind: str = "neutral", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName({"neutral": "Pill", "ok": "PillOk", "bad": "PillBad"}.get(kind, "Pill"))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

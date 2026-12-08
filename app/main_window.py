"""PySide6 main window for the YouTube Downloader.

The window is a five-page app behind a permanent sidebar:

    Home        hero, link field, format/quality, playlist checklist
    Downloads   live queue with per-item progress
    History     past downloads with search
    Settings    defaults, appearance, engine details
    About       version, links, legal note

All network work happens in worker threads; every widget update here runs on
the GUI thread because it is triggered from Qt signals.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QObject,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRectF,
    Qt,
    QThread,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, __version__, ytdlp_updater
from .downloader import (
    KIND_PLAYLIST,
    KIND_VIDEO,
    KIND_VIDEO_IN_PLAYLIST,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_SKIPPED,
)
from .format_service import (
    QUALITY_AUDIO_MP3,
    QUALITY_BEST,
    available_quality_options,
    default_quality_options,
)
from .history import HistoryStore
from .icons import draw_icon, icon
from .settings import Settings
from .theme import (
    ACCENT_LABELS,
    apply_theme,
    current_theme,
    stylesheet,
    play_logo,
    play_logo_icon,
    tokens,
)
from .utils import (
    FFmpegStatus,
    classify_url,
    detect_ffmpeg,
    ensure_dir,
    human_bytes,
    human_duration,
    is_writable_dir,
    normalize_url,
    validate_url,
)
from .widgets import (
    Card,
    Divider,
    DownloadRow,
    GradientText,
    HeroArt,
    HistoryRow,
    IconButton,
    LogoBadge,
    NavButton,
    PageHeader,
    Pill,
    SearchInput,
    SegmentedControl,
    SmoothScrollArea,
    ThumbTile,
    Toast,
    ToggleSwitch,
    Wordmark,
    _c,
    stagger_reveal,
)
from .workers import AnalyzeWorker, DownloadWorker, YtdlpUpdateWorker

COL_CHECK, COL_INDEX, COL_TITLE, COL_DURATION, COL_STATUS = range(5)

NAV_ITEMS = [
    ("home", "Home"),
    ("download", "Downloads"),
    ("clock", "History"),
    ("settings", "Settings"),
    ("info", "About"),
]


class PanelAnimator(QObject):
    """Reveal or collapse a section smoothly instead of snapping the layout."""

    DURATION = 230
    FREE = 16777215  # QWIDGETSIZE_MAX

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.widget = widget
        self._shown = False
        self._min_height = 0

        self._effect = QGraphicsOpacityEffect(widget)
        self._effect.setOpacity(0.0)
        widget.setGraphicsEffect(self._effect)

        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._grow = QPropertyAnimation(widget, b"maximumHeight", self)
        for anim in (self._fade, self._grow):
            anim.setDuration(self.DURATION)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._group = QParallelAnimationGroup(self)
        self._group.addAnimation(self._fade)
        self._group.addAnimation(self._grow)
        self._group.finished.connect(self._settle)

        widget.setMaximumHeight(0)
        widget.setVisible(False)

    def target_height(self) -> int:
        widget = self.widget
        height = widget.sizeHint().height()
        layout = widget.layout()
        if layout is not None:
            height = max(height, layout.sizeHint().height(), layout.minimumSize().height())
        return max(height, 1)

    def set_shown(self, show: bool, animate: bool = True) -> None:
        if show == self._shown:
            return
        self._shown = show
        self._group.stop()
        self._min_height = self.widget.minimumHeight()
        self.widget.setMinimumHeight(0)

        if show:
            self.widget.setMaximumHeight(0)
            self._effect.setOpacity(0.0)
            self._effect.setEnabled(True)
            self.widget.setVisible(True)
            if not animate:
                self._effect.setOpacity(1.0)
                self._effect.setEnabled(False)
                self.widget.setMaximumHeight(self.FREE)
                self.widget.setMinimumHeight(self._min_height)
                return
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._grow.setStartValue(0)
            self._grow.setEndValue(self.target_height())
        else:
            if not self.widget.isVisible():
                self.widget.setMaximumHeight(0)
                return
            if not animate:
                self.widget.setVisible(False)
                self.widget.setMaximumHeight(0)
                self._effect.setOpacity(0.0)
                self.widget.setMinimumHeight(self._min_height)
                return
            self._effect.setEnabled(True)
            self._fade.setStartValue(self._effect.opacity())
            self._fade.setEndValue(0.0)
            self._grow.setStartValue(self.widget.height())
            self._grow.setEndValue(0)

        self._group.start()

    def _settle(self) -> None:
        if self._shown:
            # A lingering effect caches the panel's pixels, which then fail to
            # repaint when the layout around them changes.
            self._effect.setEnabled(False)
            self.widget.setMaximumHeight(self.FREE)
        else:
            self.widget.setVisible(False)
            self.widget.setMaximumHeight(0)
            self._effect.setOpacity(0.0)
        self.widget.setMinimumHeight(self._min_height)


class DetailsDialog(QDialog):
    """A themed message dialog that stays readable in both colour schemes."""

    def __init__(
        self,
        parent: Optional[QWidget],
        *,
        headline: str,
        message: str,
        hint: str = "",
    ) -> None:
        super().__init__(parent)
        data = tokens()
        self.setWindowTitle(APP_NAME)
        self.setModal(True)
        self.setAutoFillBackground(True)
        self.setMinimumWidth(470)
        self.setMaximumWidth(640)

        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(data["card"]))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(data["text"]))
        self.setPalette(palette)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(12)
        glyph = QLabel("!")
        glyph.setObjectName("DialogGlyph")
        font = QFont(glyph.font())
        font.setPointSizeF(20)
        font.setWeight(QFont.Weight.Black)
        glyph.setFont(font)
        glyph.setFixedSize(30, 30)
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
        headline_label = QLabel(headline)
        headline_label.setObjectName("DlgHeadline")
        headline_label.setWordWrap(True)
        head.addWidget(headline_label, 1)
        layout.addLayout(head)

        body = QLabel(message)
        body.setObjectName("DlgMessage")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMaximumHeight(240)
        scroll.setWidget(body)
        layout.addWidget(scroll)

        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("DlgHint")
            hint_label.setWordWrap(True)
            layout.addWidget(hint_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        ok = QPushButton("OK")
        ok.setObjectName("DlgOk")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        layout.addLayout(buttons)

        self._headline = headline
        self._message = message

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(tokens()["card"]))
        painter.end()


def failure_report(summary: Dict[str, Any]) -> tuple[str, str, str]:
    """Build ``(headline, message, hint)`` for a failed download summary."""
    failed_results = [
        r for r in summary.get("results", []) if r.get("status") == STATUS_FAILED
    ]
    lines = []
    for result in failed_results:
        title = (result.get("title") or result.get("url") or "This video").strip()
        reason = (result.get("error") or "Unknown error").strip()
        lines.append(f"{title}\n    {reason}")
    count = len(failed_results) or int(summary.get("failed", 0) or 0)
    headline = "1 download failed" if count == 1 else f"{count} downloads failed"
    completed = int(summary.get("completed", 0) or 0)
    hint_parts = []
    if completed:
        hint_parts.append(f"{completed} downloaded successfully.")
    hint_parts.append("Pressing Download again retries the failed items.")
    hint_parts.append("Settings ▸ Open logs folder keeps the full yt-dlp log.")
    message = "\n\n".join(lines) or "The download did not produce a file."
    return headline, message, " ".join(hint_parts)


class Sidebar(QFrame):
    """Permanent navigation rail with the brand, page links and a theme switch."""

    navigate = Signal(int)
    theme_toggled = Signal(bool)  # True = dark

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(236)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 22, 16, 18)
        lay.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        brand.setContentsMargins(6, 0, 0, 0)
        brand.addWidget(LogoBadge(42))
        brand.addWidget(Wordmark())
        brand.addStretch(1)
        lay.addLayout(brand)
        lay.addSpacing(26)

        self.buttons: List[NavButton] = []
        for icon_name, text in NAV_ITEMS:
            btn = NavButton(icon_name, text)
            btn.clicked.connect(lambda _=False, b=btn: self._click(b))
            self.buttons.append(btn)
            lay.addWidget(btn)
            lay.addSpacing(2)

        lay.addStretch(1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("StatusLabel")
        self.status_label.setWordWrap(True)
        lay.addWidget(self.status_label)
        lay.addSpacing(8)

        self.theme_row = QWidget()
        theme_lay = QHBoxLayout(self.theme_row)
        theme_lay.setContentsMargins(6, 0, 6, 0)
        theme_lay.setSpacing(8)
        self.sun = QLabel()
        self.sun.setPixmap(icon("sun", tokens()["muted"], 15).pixmap(15, 15))
        self.switch = ToggleSwitch()
        self.switch.setToolTip("Switch between the dark and light look")
        self.moon = QLabel()
        self.moon.setPixmap(icon("moon", "#FFFFFF", 15).pixmap(15, 15))
        theme_lay.addWidget(self.sun)
        theme_lay.addWidget(self.switch)
        theme_lay.addWidget(self.moon)
        theme_lay.addStretch(1)
        lay.addWidget(self.theme_row)
        lay.addSpacing(10)

        self.version = QLabel(f"v{__version__}")
        self.version.setObjectName("VersionLabel")
        version_row = QHBoxLayout()
        version_row.setContentsMargins(6, 0, 0, 0)
        version_row.addWidget(self.version)
        version_row.addStretch(1)
        lay.addLayout(version_row)

        self.switch.toggled.connect(self.theme_toggled.emit)
        self.set_active(0)

    def _click(self, button: NavButton) -> None:
        try:
            index = self.buttons.index(button)
        except ValueError:
            return
        self.set_active(index)
        self.navigate.emit(index)

    def set_active(self, index: int) -> None:
        for i, btn in enumerate(self.buttons):
            btn.set_active(i == index)

    def set_dark(self, dark: bool) -> None:
        self.switch.set_checked_silently(dark)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)


def _setting_row(label: str, control: QWidget, hint: str = "") -> QWidget:
    """One row in a settings card: label (+ hint) on the left, control right."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 7, 0, 7)
    lay.setSpacing(16)
    texts = QVBoxLayout()
    texts.setSpacing(1)
    title = QLabel(label)
    font = title.font()
    font.setWeight(QFont.Weight.DemiBold)
    title.setFont(font)
    texts.addWidget(title)
    if hint:
        sub = QLabel(hint)
        sub.setObjectName("RowMeta")
        sub.setWordWrap(True)
        texts.addWidget(sub)
    lay.addLayout(texts, 1)
    lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


class MainWindow(QMainWindow):
    def __init__(self, settings: Optional[Settings] = None, ffmpeg: Optional[FFmpegStatus] = None):
        super().__init__()
        self.settings = settings or Settings()
        self.ffmpeg: FFmpegStatus = ffmpeg or detect_ffmpeg(
            self.settings.get("ffmpeg_location") or None
        )
        self._history = HistoryStore(self.settings.path.parent / "history.json")

        self._analysis: Optional[Dict[str, Any]] = None
        self._analysis_url: str = ""
        self._entries: List[Dict[str, Any]] = []
        self._formats: List[Dict[str, Any]] = []
        self._last_summary: Optional[Dict[str, Any]] = None
        self._pending_download = False
        self._download_playlist = False

        self._analyze_thread: Optional[QThread] = None
        self._analyze_worker: Optional[AnalyzeWorker] = None
        self._dl_thread: Optional[QThread] = None
        self._dl_worker: Optional[DownloadWorker] = None
        self._ytdlp_thread: Optional[QThread] = None
        self._ytdlp_worker: Optional[YtdlpUpdateWorker] = None
        self._ytdlp_manual = False

        self._total_tasks = 0
        self._finished_tasks = 0
        self._counts = {"completed": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        self._download_rows: List[DownloadRow] = []
        self._row_by_key: Dict[str, DownloadRow] = {}

        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self.setWindowIcon(play_logo_icon(64))
        self.resize(1220, 800)
        self.setMinimumSize(1020, 680)

        self._build_ui()
        self._apply_settings()
        self._check_ffmpeg(initial=True)
        QTimer.singleShot(1200, self._auto_update_ytdlp)

    # ------------------------------------------------------------------ #
    # UI construction
    # ------------------------------------------------------------------ #
    def _build_ui(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            theme = str(self.settings.get("theme") or "dark")
            if theme == "system":
                theme = self._system_theme()
            apply_theme(app, theme, str(self.settings.get("accent") or "violet"))
            app.setProperty("ytdl_reduce_motion",
                            bool(self.settings.get("reduce_motion", False)))

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.navigate.connect(self._goto_page)
        self.sidebar.theme_toggled.connect(self._on_theme_switch)
        layout.addWidget(self.sidebar)

        self.pages = QStackedWidget()
        self.pages.setObjectName("PageHost")
        layout.addWidget(self.pages, 1)

        self.pages.addWidget(self._build_home_page())
        self.pages.addWidget(self._build_downloads_page())
        self.pages.addWidget(self._build_history_page())
        self.pages.addWidget(self._build_settings_page())
        self.pages.addWidget(self._build_about_page())

        for btn in self.findChildren(QPushButton):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

    # -- page scaffolding ----------------------------------------------- #
    def _page(self) -> tuple[QScrollArea, QVBoxLayout]:
        content = QWidget()
        content.setObjectName("Page")
        body = QVBoxLayout(content)
        body.setContentsMargins(30, 26, 30, 28)
        body.setSpacing(16)
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        return scroll, body

    def _build_home_page(self) -> QWidget:
        scroll, body = self._page()

        hero = QWidget()
        hero_lay = QHBoxLayout(hero)
        hero_lay.setContentsMargins(2, 0, 2, 0)
        hero_lay.setSpacing(16)

        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(6)
        headline = GradientText()
        hero_copy.addWidget(headline)
        hero_sub = QLabel("Paste a YouTube link and pick a quality. Playlists, 4K and MP3 included.")
        hero_sub.setObjectName("PageSubtitle")
        hero_sub.setWordWrap(True)
        hero_copy.addWidget(hero_sub)
        hero_lay.addLayout(hero_copy, 1)

        art = HeroArt()
        hero_lay.addWidget(art, 0, Qt.AlignmentFlag.AlignVCenter)
        body.addWidget(hero)

        # ---- Link card ------------------------------------------------ #
        card = Card(elevated=True)
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(18, 18, 18, 16)
        card_lay.setSpacing(12)

        link_row = QHBoxLayout()
        link_row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste a YouTube video or playlist link")
        self.url_input.setClearButtonEnabled(True)
        self.url_input.setMinimumHeight(48)
        self.url_input.addAction(
            icon("link", tokens()["muted"], 18), QLineEdit.ActionPosition.LeadingPosition
        )
        self.url_input.returnPressed.connect(self._on_start)
        self.url_input.textChanged.connect(self._on_url_changed)

        self.btn_paste = IconButton("link", "Paste from the clipboard", 46, 18)
        self.btn_paste.clicked.connect(self._on_paste)

        self.btn_start = QPushButton("Download")
        self.btn_start.setObjectName("Primary")
        self.btn_start.setMinimumHeight(48)
        self.btn_start.setMinimumWidth(160)
        self.btn_start.clicked.connect(self._on_start)
        self.btn_start.setDefault(True)

        link_row.addWidget(self.url_input, 1)
        link_row.addWidget(self.btn_paste)
        link_row.addWidget(self.btn_start)
        card_lay.addLayout(link_row)

        options = QHBoxLayout()
        options.setSpacing(10)
        self.format_seg = SegmentedControl([("video", "MP4"), ("audio", "MP3")])
        self.format_seg.changed.connect(self._on_format_changed)
        self.btn_video = self.format_seg.button("video")
        self.btn_audio = self.format_seg.button("audio")
        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(190)
        self.quality_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        options.addWidget(self.format_seg, 0)
        options.addWidget(self.quality_combo, 0)
        options.addStretch(1)
        self.btn_more = QPushButton("More options")
        self.btn_more.setObjectName("Link")
        self.btn_more.setCheckable(True)
        self.btn_more.toggled.connect(self._on_toggle_more)
        options.addWidget(self.btn_more)
        card_lay.addLayout(options)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.status_hint = QLabel("")
        self.status_hint.setObjectName("Hint")
        self.status_hint.setWordWrap(True)
        status_row.addWidget(self.status_hint, 1)
        card_lay.addLayout(status_row)

        save_row = QHBoxLayout()
        save_row.setSpacing(8)
        self.lbl_saved = QLabel("")
        self.lbl_saved.setObjectName("Hint")
        self.btn_change = QPushButton("Change folder")
        self.btn_change.setObjectName("Link")
        self.btn_open = QPushButton("Open")
        self.btn_open.setObjectName("Link")
        self.btn_change.clicked.connect(self._on_browse)
        self.btn_open.clicked.connect(self._open_output_folder)
        save_row.addWidget(self.lbl_saved, 1)
        save_row.addWidget(self.btn_change)
        save_row.addWidget(self.btn_open)
        card_lay.addLayout(save_row)

        # ---- More options -------------------------------------------- #
        self.more_panel = QWidget()
        more_lay = QVBoxLayout(self.more_panel)
        more_lay.setContentsMargins(0, 6, 0, 0)
        more_lay.setSpacing(8)
        self.chk_skip_existing = QCheckBox("Skip files that already exist")
        self.chk_playlist_folder = QCheckBox("Separate folder per playlist")
        more_lay.addWidget(self.chk_skip_existing)
        more_lay.addWidget(self.chk_playlist_folder)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_view.setMinimumHeight(120)
        self.log_view.setVisible(False)
        more_lay.addWidget(self.log_view)
        self.btn_log = QPushButton("Show details")
        self.btn_log.setObjectName("Link")
        self.btn_log.setCheckable(True)
        self.btn_log.toggled.connect(self._on_toggle_log)
        log_row = QHBoxLayout()
        log_row.addWidget(self.btn_log)
        log_row.addStretch(1)
        more_lay.addLayout(log_row)
        self.more_panel.setVisible(False)
        card_lay.addWidget(self.more_panel)

        # ---- Playlist checklist -------------------------------------- #
        self.playlist_panel = QWidget()
        pl_lay = QVBoxLayout(self.playlist_panel)
        pl_lay.setContentsMargins(0, 4, 0, 0)
        pl_lay.setSpacing(8)
        pl_head = QHBoxLayout()
        pl_head.setSpacing(6)
        self.lbl_playlist = QLabel("")
        self.lbl_playlist.setObjectName("SectionLabel")
        self.btn_playlist_all = QPushButton("Download playlist")
        self.btn_playlist_all.setObjectName("Link")
        self.btn_all = QPushButton("All")
        self.btn_all.setObjectName("Link")
        self.btn_none = QPushButton("None")
        self.btn_none.setObjectName("Link")
        self.btn_all.clicked.connect(lambda: self._set_all_checks(True))
        self.btn_none.clicked.connect(lambda: self._set_all_checks(False))
        self.btn_playlist_all.clicked.connect(self._on_download_playlist)
        pl_head.addWidget(self.lbl_playlist, 1)
        pl_head.addWidget(self.btn_playlist_all)
        pl_head.addWidget(self.btn_all)
        pl_head.addWidget(self.btn_none)
        pl_lay.addLayout(pl_head)

        self.playlist_table = QTableWidget(0, 5)
        self.playlist_table.setHorizontalHeaderLabels(["", "#", "Title", "Length", "Status"])
        hdr = self.playlist_table.horizontalHeader()
        hdr.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        for c in (COL_CHECK, COL_INDEX, COL_DURATION, COL_STATUS):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.playlist_table.verticalHeader().setVisible(False)
        self.playlist_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.playlist_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.playlist_table.setMinimumHeight(180)
        pl_lay.addWidget(self.playlist_table)
        self.playlist_panel.setVisible(False)
        card_lay.addWidget(self.playlist_panel)

        body.addWidget(card)

        self.ffmpeg_banner = QLabel()
        self.ffmpeg_banner.setWordWrap(True)
        self.ffmpeg_banner.setVisible(False)
        body.addWidget(self.ffmpeg_banner)

        # ---- Recent downloads ---------------------------------------- #
        recent_head = QHBoxLayout()
        recent_title = QLabel("Recent downloads")
        recent_title.setObjectName("H2")
        self.btn_see_all = QPushButton("See all →")
        self.btn_see_all.setObjectName("Link")
        self.btn_see_all.clicked.connect(lambda: self._goto_page(2))
        recent_head.addWidget(recent_title)
        recent_head.addStretch(1)
        recent_head.addWidget(self.btn_see_all)
        body.addLayout(recent_head)

        self.recent_row = QHBoxLayout()
        self.recent_row.setSpacing(12)
        body.addLayout(self.recent_row)
        body.addStretch(1)

        self._more_anim = PanelAnimator(self.more_panel)
        self._playlist_anim = PanelAnimator(self.playlist_panel)
        self._log_anim = PanelAnimator(self.log_view)
        return scroll

    def _build_downloads_page(self) -> QWidget:
        scroll, body = self._page()

        clear_btn = QPushButton("Clear all")
        clear_btn.setObjectName("Soft")
        clear_btn.clicked.connect(self._clear_downloads)
        body.addWidget(PageHeader("Downloads", "Manage your downloads", clear_btn))

        self.progress_panel = Card()
        pr_lay = QVBoxLayout(self.progress_panel)
        pr_lay.setContentsMargins(18, 16, 18, 16)
        pr_lay.setSpacing(8)
        top = QHBoxLayout()
        self.lbl_current = QLabel("Ready")
        self.lbl_current.setObjectName("Current")
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("Soft")
        self.btn_cancel.setVisible(False)
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._on_cancel)
        top.addWidget(self.lbl_current, 1)
        top.addWidget(self.btn_cancel)
        pr_lay.addLayout(top)
        self.bar_current = QProgressBar()
        self.bar_current.setRange(0, 1000)
        self.bar_current.setValue(0)
        self.bar_current.setTextVisible(False)
        pr_lay.addWidget(self.bar_current)
        self.lbl_stats = QLabel("")
        self.lbl_stats.setObjectName("Hint")
        pr_lay.addWidget(self.lbl_stats)
        self.progress_panel.setVisible(False)
        body.addWidget(self.progress_panel)

        self.downloads_host = QWidget()
        self.downloads_list = QVBoxLayout(self.downloads_host)
        self.downloads_list.setContentsMargins(0, 0, 0, 0)
        self.downloads_list.setSpacing(10)
        body.addWidget(self.downloads_host)

        self.downloads_empty = QWidget()
        empty_lay = QVBoxLayout(self.downloads_empty)
        empty_lay.setContentsMargins(0, 26, 0, 26)
        empty_lay.setSpacing(6)
        empty_title = QLabel("Nothing downloading")
        empty_title.setObjectName("H2")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_note = QLabel("Paste a link on Home to start your first download.")
        empty_note.setObjectName("PageSubtitle")
        empty_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_btn = QPushButton("Go to Home")
        empty_btn.setObjectName("Soft")
        empty_btn.clicked.connect(lambda: self._goto_page(0))
        empty_row = QHBoxLayout()
        empty_row.addStretch(1)
        empty_row.addWidget(empty_btn)
        empty_row.addStretch(1)
        empty_lay.addWidget(empty_title)
        empty_lay.addWidget(empty_note)
        empty_lay.addSpacing(6)
        empty_lay.addLayout(empty_row)
        body.addWidget(self.downloads_empty)
        body.addStretch(1)

        self._progress_anim = PanelAnimator(self.progress_panel)
        self._bar_anim = QPropertyAnimation(self.bar_current, b"value", self)
        self._bar_anim.setDuration(260)
        self._bar_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        return scroll

    def _build_history_page(self) -> QWidget:
        scroll, body = self._page()
        self.history_search = SearchInput("Search history…")
        self.history_search.textChanged.connect(self._refresh_history)
        body.addWidget(PageHeader("Download History", "Your past downloads", self.history_search))

        self.history_host = QWidget()
        self.history_list = QVBoxLayout(self.history_host)
        self.history_list.setContentsMargins(0, 0, 0, 0)
        self.history_list.setSpacing(10)
        body.addWidget(self.history_host)

        self.history_empty = QLabel("No downloads yet. Your finished files will appear here.")
        self.history_empty.setObjectName("PageSubtitle")
        self.history_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(self.history_empty)
        body.addStretch(1)
        return scroll

    def _build_settings_page(self) -> QWidget:
        scroll, body = self._page()
        body.addWidget(PageHeader("Settings", "Customize your experience"))

        download_card = Card()
        dl_lay = QVBoxLayout(download_card)
        dl_lay.setContentsMargins(20, 16, 20, 16)
        dl_lay.setSpacing(2)
        head = QLabel("Download Settings")
        head.setObjectName("H2")
        dl_lay.addWidget(head)
        dl_lay.addSpacing(6)

        self.settings_format_seg = SegmentedControl([("video", "MP4"), ("audio", "MP3")])
        self.settings_format_seg.changed.connect(self._on_settings_format)
        dl_lay.addWidget(_setting_row("Default format", self.settings_format_seg))

        self.settings_quality_combo = QComboBox()
        self.settings_quality_combo.setMinimumWidth(170)
        self.settings_quality_combo.currentIndexChanged.connect(self._on_settings_quality)
        dl_lay.addWidget(_setting_row("Default quality", self.settings_quality_combo))

        folder_row = QWidget()
        folder_lay = QHBoxLayout(folder_row)
        folder_lay.setContentsMargins(0, 0, 0, 0)
        folder_lay.setSpacing(8)
        self.settings_folder = QLabel("")
        self.settings_folder.setObjectName("RowMeta")
        folder_lay.addWidget(self.settings_folder, 1)
        browse = QPushButton("Browse")
        browse.setObjectName("Soft")
        browse.clicked.connect(self._on_browse)
        folder_lay.addWidget(browse)
        dl_lay.addWidget(_setting_row("Download folder", folder_row))

        self.embed_metadata_switch = ToggleSwitch()
        self.embed_metadata_switch.toggled.connect(self._on_embed_metadata)
        dl_lay.addWidget(_setting_row("Embed metadata", self.embed_metadata_switch,
                                      "Write title, artist and cover details into the file"))

        self.embed_thumbnail_switch = ToggleSwitch()
        self.embed_thumbnail_switch.toggled.connect(self._on_embed_thumbnail)
        dl_lay.addWidget(_setting_row("Embed thumbnail", self.embed_thumbnail_switch,
                                      "Add the video thumbnail as cover art"))

        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(1, 10)
        self.retries_spin.valueChanged.connect(self._on_retries)
        dl_lay.addWidget(_setting_row("Retries", self.retries_spin,
                                      "Attempts per download when the network drops"))

        self.fragments_spin = QSpinBox()
        self.fragments_spin.setRange(1, 8)
        self.fragments_spin.valueChanged.connect(self._on_fragments)
        dl_lay.addWidget(_setting_row("Parallel fragments", self.fragments_spin,
                                      "Higher is faster; lower avoids YouTube throttling"))
        body.addWidget(download_card)

        general_card = Card()
        gen_lay = QVBoxLayout(general_card)
        gen_lay.setContentsMargins(20, 16, 20, 16)
        gen_lay.setSpacing(2)
        head2 = QLabel("General Settings")
        head2.setObjectName("H2")
        gen_lay.addWidget(head2)
        gen_lay.addSpacing(6)

        self.theme_seg = SegmentedControl(
            [("light", "Light"), ("dark", "Dark"), ("system", "System")]
        )
        self.theme_seg.changed.connect(self._on_theme_chosen)
        gen_lay.addWidget(_setting_row("Theme", self.theme_seg))

        self.notify_switch = ToggleSwitch()
        self.notify_switch.toggled.connect(self._on_notifications)
        gen_lay.addWidget(_setting_row("Show notifications", self.notify_switch,
                                       "Tell you when a download finishes"))

        self.auto_update_switch = ToggleSwitch()
        self.auto_update_switch.toggled.connect(self._on_auto_update)
        gen_lay.addWidget(_setting_row("Auto check for updates", self.auto_update_switch,
                                       "Look for a newer yt-dlp once per day"))

        self.accent_combo = QComboBox()
        self.accent_combo.setMinimumWidth(170)
        for key, label in ACCENT_LABELS.items():
            self.accent_combo.addItem(label, key)
        self.accent_combo.currentIndexChanged.connect(self._on_accent)
        gen_lay.addWidget(_setting_row("Accent colour", self.accent_combo,
                                       "Recolour buttons, links and highlights"))

        self.reduce_motion_switch = ToggleSwitch()
        self.reduce_motion_switch.toggled.connect(self._on_reduce_motion)
        gen_lay.addWidget(_setting_row("Reduce motion", self.reduce_motion_switch,
                                       "Turn off slides and fades for a calmer UI"))
        body.addWidget(general_card)

        after_card = Card()
        after_lay = QVBoxLayout(after_card)
        after_lay.setContentsMargins(20, 16, 20, 16)
        after_lay.setSpacing(2)
        head_after = QLabel("After a download")
        head_after.setObjectName("H2")
        after_lay.addWidget(head_after)
        after_lay.addSpacing(6)

        self.auto_open_file_switch = ToggleSwitch()
        self.auto_open_file_switch.toggled.connect(self._on_auto_open_file)
        after_lay.addWidget(_setting_row("Open the finished file", self.auto_open_file_switch,
                                         "Play it in your default media app"))

        self.auto_open_folder_switch = ToggleSwitch()
        self.auto_open_folder_switch.toggled.connect(self._on_auto_open_folder)
        after_lay.addWidget(_setting_row("Open the download folder", self.auto_open_folder_switch,
                                         "Show the folder when a batch finishes"))
        body.addWidget(after_card)

        engine_card = Card()
        eng_lay = QVBoxLayout(engine_card)
        eng_lay.setContentsMargins(20, 16, 20, 16)
        eng_lay.setSpacing(2)
        head3 = QLabel("Engine")
        head3.setObjectName("H2")
        eng_lay.addWidget(head3)
        eng_lay.addSpacing(6)

        self.ffmpeg_indicator = QLabel("")
        ffmpeg_row = QWidget()
        fr_lay = QHBoxLayout(ffmpeg_row)
        fr_lay.setContentsMargins(0, 0, 0, 0)
        fr_lay.setSpacing(8)
        fr_lay.addWidget(self.ffmpeg_indicator, 1)
        choose_ffmpeg = QPushButton("Set location…")
        choose_ffmpeg.setObjectName("Soft")
        choose_ffmpeg.clicked.connect(self._choose_ffmpeg_location)
        fr_lay.addWidget(choose_ffmpeg)
        eng_lay.addWidget(_setting_row("FFmpeg", ffmpeg_row,
                                       "Required for high-resolution merges and MP3"))

        self.ytdlp_indicator = QLabel("")
        self.ytdlp_indicator.setObjectName("RowMeta")
        yt_row = QWidget()
        yr_lay = QHBoxLayout(yt_row)
        yr_lay.setContentsMargins(0, 0, 0, 0)
        yr_lay.setSpacing(8)
        yr_lay.addWidget(self.ytdlp_indicator, 1)
        self.btn_ytdlp_update = QPushButton("Check now")
        self.btn_ytdlp_update.setObjectName("Soft")
        self.btn_ytdlp_update.clicked.connect(lambda: self._start_ytdlp_update(manual=True))
        yr_lay.addWidget(self.btn_ytdlp_update)
        self.btn_ytdlp_rollback = QPushButton("Roll back")
        self.btn_ytdlp_rollback.setObjectName("Link")
        self.btn_ytdlp_rollback.clicked.connect(self._rollback_ytdlp)
        yr_lay.addWidget(self.btn_ytdlp_rollback)
        eng_lay.addWidget(_setting_row("yt-dlp", yt_row,
                                       "The downloader engine, updated from PyPI"))

        logs_row = QWidget()
        logs_lay = QHBoxLayout(logs_row)
        logs_lay.setContentsMargins(0, 0, 0, 0)
        logs_lay.setSpacing(8)
        logs_lay.addStretch(1)
        open_logs = QPushButton("Open logs folder")
        open_logs.setObjectName("Soft")
        open_logs.clicked.connect(self._open_logs_folder)
        logs_lay.addWidget(open_logs)
        eng_lay.addWidget(_setting_row("Logs", logs_row,
                                       "Full yt-dlp output for every run"))
        body.addWidget(engine_card)
        body.addStretch(1)

        self.act_ytdlp_update = self.btn_ytdlp_update  # legacy handle
        self.act_ytdlp_rollback = self.btn_ytdlp_rollback
        return scroll

    def _build_about_page(self) -> QWidget:
        scroll, body = self._page()
        body.addWidget(PageHeader("About", "Everything this app does, and what it does not"))

        card = Card(elevated=True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(LogoBadge(56))
        titles = QVBoxLayout()
        titles.setSpacing(1)
        name = QLabel(APP_NAME)
        name.setObjectName("H2")
        version = QLabel(f"Version {__version__} · Windows")
        version.setObjectName("PageSubtitle")
        titles.addWidget(name)
        titles.addWidget(version)
        head.addLayout(titles)
        head.addStretch(1)
        lay.addLayout(head)

        description = QLabel(
            "A PySide6 + yt-dlp downloader for YouTube videos, playlists and audio. "
            "No ads, no accounts, no telemetry — it only talks to the sites you ask it to."
        )
        description.setObjectName("Muted")
        description.setWordWrap(True)
        lay.addWidget(description)
        lay.addWidget(Divider())

        for title, detail in (
            ("4K video", "Pick a preset or inspect the exact formats before downloading."),
            ("MP3 audio", "Extract the soundtrack with cover art and metadata."),
            ("Playlists", "Tick the videos you want; each one reports its own status."),
            ("Everything bundled", "FFmpeg, yt-dlp and the JS runtime ship inside the app."),
        ):
            row = QWidget()
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(0, 4, 0, 4)
            row_lay.setSpacing(10)
            tick = QLabel("✓")
            tick.setStyleSheet(f"color:{tokens()['accent']}; font-weight:800;")
            tick.setFixedWidth(16)
            row_lay.addWidget(tick, 0, Qt.AlignmentFlag.AlignTop)
            text = QVBoxLayout()
            text.setSpacing(1)
            heading = QLabel(title)
            heading.setObjectName("RowTitle")
            body_label = QLabel(detail)
            body_label.setObjectName("RowMeta")
            body_label.setWordWrap(True)
            text.addWidget(heading)
            text.addWidget(body_label)
            row_lay.addLayout(text, 1)
            lay.addWidget(row)

        lay.addWidget(Divider())
        links = QHBoxLayout()
        links.setSpacing(8)
        gh = QPushButton("Source on GitHub")
        gh.setObjectName("Soft")
        gh.clicked.connect(self._open_github)
        releases = QPushButton("All releases")
        releases.setObjectName("Link")
        releases.clicked.connect(self._open_releases)
        links.addWidget(gh)
        links.addWidget(releases)
        links.addStretch(1)
        lay.addLayout(links)

        legal = QLabel("Only download content you own or are authorised to download, "
                       "and follow the terms of the site you use.")
        legal.setObjectName("PageSubtitle")
        legal.setWordWrap(True)
        lay.addWidget(legal)
        body.addWidget(card)
        body.addStretch(1)
        return scroll

    # ------------------------------------------------------------------ #
    # Pages, theme, small UI toggles
    # ------------------------------------------------------------------ #
    def _goto_page(self, index: int) -> None:
        index = max(0, min(self.pages.count() - 1, int(index)))
        self.sidebar.set_active(index)
        if self.pages.currentIndex() == index:
            return
        page = self.pages.widget(index)
        self.pages.setCurrentIndex(index)
        if page is None or not self.isVisible() or not self._animations_enabled():
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(240)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        self._page_anim = anim
        anim.start()

    @staticmethod
    def _system_theme() -> str:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            try:
                from PySide6.QtCore import Qt as _Qt

                if app.styleHints().colorScheme() == _Qt.ColorScheme.Light:
                    return "light"
            except Exception:
                pass
        return "dark"

    def _on_theme_switch(self, dark: bool) -> None:
        self._set_theme("dark" if dark else "light", remember=True)

    def _on_theme_chosen(self, key: str) -> None:
        self._set_theme(key, remember=True)

    def _set_theme(self, key: str, remember: bool = False) -> None:
        self.settings.set("theme", key)
        resolved = self._system_theme() if key == "system" else key
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, resolved, str(self.settings.get("accent") or "violet"))
        self.sidebar.set_dark(resolved == "dark")
        for button in self.findChildren(QPushButton):
            button.update()
        for widget in self.findChildren(QWidget):
            widget.update()
        self._apply_dark_titlebar(resolved == "dark")
        if remember:
            self._save_settings()

    def _apply_dark_titlebar(self, dark: bool) -> None:
        """Ask Windows for a dark title bar so the frame matches the page."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            hwnd = int(self.winId())
            value = ctypes.c_int(1 if dark else 0)
            for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (19 on older builds)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
        except Exception:
            pass

    def _set_status(self, text: str, timeout_ms: int = 0) -> None:
        self.sidebar.set_status(text)
        if timeout_ms:
            QTimer.singleShot(timeout_ms, lambda: self.sidebar.set_status(""))

    def _animations_enabled(self) -> bool:
        return not bool(self.settings.get("reduce_motion", False))

    def _toast(self, text: str, kind: str = "info") -> None:
        """Slide a short notification into the top-right corner."""
        parent = self.centralWidget()
        if parent is None or not text:
            return
        try:
            Toast(parent, text, kind).show_toast(animate=self._animations_enabled())
        except Exception:
            pass

    def _open_file(self, path: str) -> None:
        """Open a downloaded file in the user's default media app."""
        if not path:
            return
        target = Path(path)
        if not target.is_file():
            self._open_folder(str(target.parent) if str(target.parent) else self.output_edit_path())
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # noqa: S606 - user chosen file
            else:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices

                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        except Exception as exc:
            QMessageBox.warning(self, "Cannot open file", f"{target}\n\n{exc}")

    def _open_file_folder(self, path: str) -> None:
        folder = str(Path(path).parent) if path else self.output_edit_path()
        self._open_folder(folder)

    def _open_download_row(self, row: DownloadRow) -> None:
        path = getattr(row, "file_path", "")
        if path and Path(path).is_file():
            self._open_file(path)
        else:
            self._open_output_folder()

    def _maybe_auto_open(self, path: str) -> None:
        if getattr(self, "_auto_opened", False):
            return
        if self.settings.get("auto_open_file", False) and path:
            self._auto_opened = True
            QTimer.singleShot(350, lambda p=path: self._open_file(p))
        elif self.settings.get("auto_open_folder", False):
            self._auto_opened = True
            QTimer.singleShot(350, self._open_output_folder)

    @Slot(bool)
    def _on_toggle_more(self, checked: bool) -> None:
        self._more_anim.set_shown(checked)
        self.btn_more.setText("Hide options" if checked else "More options")

    @Slot(bool)
    def _on_toggle_log(self, checked: bool) -> None:
        self._log_anim.set_shown(checked)
        self.btn_log.setText("Hide details" if checked else "Show details")

    def _set_bar(self, value: int) -> None:
        value = max(0, min(1000, int(value)))
        if not self.isVisible():
            self.bar_current.setValue(value)
            return
        self._bar_anim.stop()
        self._bar_anim.setStartValue(self.bar_current.value())
        self._bar_anim.setEndValue(value)
        self._bar_anim.start()

    def _update_saved_label(self) -> None:
        path = self.output_edit_path()
        self.lbl_saved.setText(f"Saved to  {path}")
        self.lbl_saved.setToolTip(path)
        self.settings_folder.setText(path)
        self.settings_folder.setToolTip(path)

    def output_edit_path(self) -> str:
        return self.settings.get("output_dir") or ""

    # -- history / downloads lists -------------------------------------- #
    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _refresh_recent(self) -> None:
        while self.recent_row.count():
            item = self.recent_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        entries = self._history.items()[:3]
        if not entries:
            hint = QLabel("No downloads yet — your recent files will show up here.")
            hint.setObjectName("PageSubtitle")
            self.recent_row.addWidget(hint)
            self.recent_row.addStretch(1)
            return
        cards = []
        for entry in entries:
            card = self._recent_card(entry)
            self.recent_row.addWidget(card)
            cards.append(card)
        self.recent_row.addStretch(1)
        if cards and self._animations_enabled():
            stagger_reveal(cards)

    def _recent_card(self, entry: dict) -> QWidget:
        card = Card()
        card.setFixedWidth(232)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 10, 10, 12)
        lay.setSpacing(6)
        lay.addWidget(ThumbTile(entry.get("title", ""), 210, 96))
        title = QLabel(entry.get("title", "Untitled"))
        title.setObjectName("RowTitle")
        title.setWordWrap(False)
        title.setToolTip(entry.get("title", ""))
        meta = QLabel(entry.get("meta", ""))
        meta.setObjectName("RowMeta")
        lay.addWidget(title)
        lay.addWidget(meta)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch(1)
        path = entry.get("path") or ""
        open_btn = QPushButton("Open")
        open_btn.setObjectName("Link")
        open_btn.clicked.connect(lambda _=False, p=path: self._open_file(p))
        actions.addWidget(open_btn)
        lay.addLayout(actions)
        return card

    def _refresh_history(self, *_args) -> None:
        self._clear_layout(self.history_list)
        query = self.history_search.text() if hasattr(self, "history_search") else ""
        entries = self._history.search(query)
        for entry in entries:
            row = HistoryRow(entry)
            row.open_file_clicked.connect(self._open_file)
            row.open_folder_clicked.connect(self._open_file_folder)
            self.history_list.addWidget(row)
        self.history_empty.setVisible(not entries)
        self.history_empty.setText(
            "No downloads match that search." if query else
            "No downloads yet. Your finished files will appear here."
        )
        self._refresh_recent()

    def _open_record_folder(self, entry: dict) -> None:
        path = entry.get("path") or ""
        folder = str(Path(path).parent) if path else self.output_edit_path()
        self._open_folder(folder)

    def _refresh_downloads_empty(self) -> None:
        self.downloads_empty.setVisible(not self._download_rows)

    def _clear_downloads(self) -> None:
        if self._dl_thread is not None:
            return
        self._download_rows = []
        self._row_by_key = {}
        self._clear_layout(self.downloads_list)
        self._progress_anim.set_shown(False, animate=False)
        self.lbl_current.setText("Ready")
        self.lbl_stats.setText("")
        self._set_bar(0)
        self._refresh_downloads_empty()

    # ------------------------------------------------------------------ #
    # Settings
    # ------------------------------------------------------------------ #
    def _apply_settings(self) -> None:
        audio_mode = self.settings.get("output_mode", "video") == "audio"
        self.format_seg.set_value("audio" if audio_mode else "video", silent=True)
        self.settings_format_seg.set_value("audio" if audio_mode else "video", silent=True)
        self.chk_skip_existing.setChecked(bool(self.settings.get("skip_existing", True)))
        self.chk_playlist_folder.setChecked(bool(self.settings.get("make_playlist_folder", True)))

        options = default_quality_options(self.ffmpeg.usable)
        preferred = self.settings.get("quality", QUALITY_BEST)
        self._reload_quality_combo(options, preferred)
        self._reload_settings_quality(options, preferred)

        theme = str(self.settings.get("theme") or "dark")
        self.theme_seg.set_value(theme, silent=True)
        self.sidebar.set_dark((self._system_theme() if theme == "system" else theme) != "light")
        self.notify_switch.set_checked_silently(bool(self.settings.get("show_notifications", True)))
        self.auto_update_switch.set_checked_silently(
            bool(self.settings.get("auto_update_ytdlp", True))
        )
        self.embed_metadata_switch.set_checked_silently(
            bool(self.settings.get("embed_metadata", True)))
        self.embed_thumbnail_switch.set_checked_silently(
            bool(self.settings.get("embed_thumbnail", False)))
        self.auto_open_file_switch.set_checked_silently(
            bool(self.settings.get("auto_open_file", False)))
        self.auto_open_folder_switch.set_checked_silently(
            bool(self.settings.get("auto_open_folder", False)))
        self.reduce_motion_switch.set_checked_silently(
            bool(self.settings.get("reduce_motion", False)))
        for spin, key, fallback in (
            (self.retries_spin, "retries", 3),
            (self.fragments_spin, "concurrent_fragments", 2),
        ):
            spin.blockSignals(True)
            spin.setValue(int(self.settings.get(key, fallback)))
            spin.blockSignals(False)
        self.accent_combo.blockSignals(True)
        accent_index = self.accent_combo.findData(
            str(self.settings.get("accent") or "violet"))
        if accent_index >= 0:
            self.accent_combo.setCurrentIndex(accent_index)
        self.accent_combo.blockSignals(False)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setProperty("ytdl_reduce_motion",
                            bool(self.settings.get("reduce_motion", False)))
        self._on_format_changed()
        self._refresh_ytdlp_indicator()
        self._update_saved_label()
        self._refresh_history()
        self._refresh_downloads_empty()

        geo = self.settings.get("window_geometry")
        if geo:
            try:
                from PySide6.QtCore import QByteArray

                self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
            except Exception:
                pass

    def _save_settings(self) -> None:
        import base64

        geometry = base64.b64encode(bytes(self.saveGeometry())).decode("ascii")
        self.settings.update({
            "output_dir": self.output_edit_path(),
            "quality": self.quality_combo.currentData() or QUALITY_BEST,
            "output_mode": "audio" if self._is_audio_mode() else "video",
            "make_playlist_folder": self.chk_playlist_folder.isChecked(),
            "skip_existing": self.chk_skip_existing.isChecked(),
            "auto_update_ytdlp": self.auto_update_switch.isChecked(),
            "show_notifications": self.notify_switch.isChecked(),
            "accent": self.accent_combo.currentData() or "violet",
            "reduce_motion": self.reduce_motion_switch.isChecked(),
            "auto_open_file": self.auto_open_file_switch.isChecked(),
            "auto_open_folder": self.auto_open_folder_switch.isChecked(),
            "embed_metadata": self.embed_metadata_switch.isChecked(),
            "embed_thumbnail": self.embed_thumbnail_switch.isChecked(),
            "retries": self.retries_spin.value(),
            "concurrent_fragments": self.fragments_spin.value(),
            "window_geometry": geometry,
        })
        self.settings.save()

    def _on_settings_format(self, key: str) -> None:
        self.format_seg.set_value(key, silent=True)
        self._on_format_changed()

    def _on_settings_quality(self, *_args) -> None:
        key = self.settings_quality_combo.currentData()
        if not key:
            return
        self.settings.set("quality", key)
        index = self.quality_combo.findData(key)
        if index >= 0:
            self.quality_combo.setCurrentIndex(index)

    def _on_notifications(self, checked: bool) -> None:
        self.settings.set("show_notifications", bool(checked))
        self._save_settings()

    def _on_auto_update(self, checked: bool) -> None:
        self.settings.set("auto_update_ytdlp", bool(checked))
        self._save_settings()

    def _on_accent(self, *_args) -> None:
        key = self.accent_combo.currentData() or "violet"
        self.settings.set("accent", key)
        self._set_theme(str(self.settings.get("theme") or "dark"), remember=True)
        self._toast("Accent updated")

    def _on_reduce_motion(self, checked: bool) -> None:
        self.settings.set("reduce_motion", bool(checked))
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setProperty("ytdl_reduce_motion", bool(checked))
        self._save_settings()

    def _on_auto_open_file(self, checked: bool) -> None:
        self.settings.set("auto_open_file", bool(checked))
        self._save_settings()

    def _on_auto_open_folder(self, checked: bool) -> None:
        self.settings.set("auto_open_folder", bool(checked))
        self._save_settings()

    def _on_embed_metadata(self, checked: bool) -> None:
        self.settings.set("embed_metadata", bool(checked))
        self._save_settings()

    def _on_embed_thumbnail(self, checked: bool) -> None:
        self.settings.set("embed_thumbnail", bool(checked))
        self._save_settings()

    def _on_retries(self, value: int) -> None:
        self.settings.set("retries", int(value))
        self._save_settings()

    def _on_fragments(self, value: int) -> None:
        self.settings.set("concurrent_fragments", int(value))
        self._save_settings()

    def _open_github(self) -> None:
        self._open_url("https://github.com/amuejunankar/Youtube-Downloader")

    def _open_releases(self) -> None:
        self._open_url("https://github.com/amuejunankar/Youtube-Downloader/releases")

    @staticmethod
    def _open_url(url: str) -> None:
        try:
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl

            QDesktopServices.openUrl(QUrl(url))
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # FFmpeg
    # ------------------------------------------------------------------ #
    def _check_ffmpeg(self, initial: bool = False) -> None:
        st = self.ffmpeg
        if st.usable:
            self.ffmpeg_banner.setVisible(False)
            self.ffmpeg_indicator.setText(f"Ready · {st.source}")
            self.ffmpeg_indicator.setStyleSheet(f"color:{tokens()['success']}; font-weight:600;")
            self.ffmpeg_indicator.setToolTip(st.describe())
        else:
            if st.broken:
                self.ffmpeg_banner.setText(
                    "FFmpeg was found but could not run, so high-resolution merging and "
                    "MP3 conversion are unavailable. Downloads fall back to single-file "
                    "formats. Set its location in Settings ▸ FFmpeg."
                )
            else:
                self.ffmpeg_banner.setText(
                    "FFmpeg not found: high-resolution video and MP3 conversion are "
                    "unavailable. Downloads use single-file formats instead. Install it "
                    "with winget install Gyan.FFmpeg, or set its location in Settings."
                )
            self.ffmpeg_banner.setStyleSheet(
                f"background:{tokens()['accent_soft']}; color:{tokens()['warn']};"
                f"border:1px solid {tokens()['line']}; border-radius:12px; padding:10px 12px;"
            )
            self.ffmpeg_banner.setVisible(True)
            self.ffmpeg_indicator.setText("Broken" if st.broken else "Missing")
            self.ffmpeg_indicator.setStyleSheet(f"color:{tokens()['danger']}; font-weight:600;")
            self.ffmpeg_indicator.setToolTip(st.describe())
        if not initial:
            self._reload_quality_combo(
                default_quality_options(st.usable),
                self.quality_combo.currentData() or QUALITY_BEST,
            )
            self.btn_audio.setEnabled(st.usable)

    def _choose_ffmpeg_location(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select the folder containing ffmpeg/ffprobe")
        if not path:
            return
        self.settings.set("ffmpeg_location", path)
        self.settings.save()
        self.ffmpeg = detect_ffmpeg(path)
        self._check_ffmpeg()
        self._log(f"FFmpeg re-detected: {self.ffmpeg.describe()}")
        self.btn_audio.setEnabled(self.ffmpeg.usable)

    # ------------------------------------------------------------------ #
    # yt-dlp updates
    # ------------------------------------------------------------------ #
    def _ytdlp_label(self, status: Optional[Dict[str, Any]] = None) -> str:
        status = status or ytdlp_updater.active_status()
        version = status.get("version") or "unknown"
        source = "updated" if status.get("source") == "updated" else "bundled"
        return f"yt-dlp {version} · {source}"

    def _refresh_ytdlp_indicator(self, text: Optional[str] = None) -> None:
        status = ytdlp_updater.active_status()
        label = text or self._ytdlp_label(status)
        if hasattr(self, "ytdlp_indicator"):
            self.ytdlp_indicator.setText(label)
        tip = [f"yt-dlp {status.get('version') or 'unknown'} ({status.get('source')})"]
        if status.get("path"):
            tip.append(str(status["path"]))
        tip.append("Check now installs a newer copy for this account.")
        tip.append("Roll back returns to the previous or bundled copy.")
        if hasattr(self, "ytdlp_indicator"):
            self.ytdlp_indicator.setToolTip("\n".join(tip))

    def _auto_update_ytdlp(self) -> None:
        if not self.settings.get("auto_update_ytdlp", True):
            return
        if self._ytdlp_thread is not None or not ytdlp_updater.check_due():
            return
        self._start_ytdlp_update(manual=False)

    def _start_ytdlp_update(self, manual: bool) -> None:
        if self._ytdlp_thread is not None:
            return
        if self._dl_thread is not None:
            if manual:
                self._set_hint("A download is running; check for updates when it finishes.", "Hint")
            return
        self._ytdlp_manual = manual
        self.act_ytdlp_update.setEnabled(False)
        self.act_ytdlp_rollback.setEnabled(False)
        if manual:
            self._set_status("Checking PyPI for a newer yt-dlp…")
        self._log("Checking PyPI for a yt-dlp update…")
        self._ytdlp_thread = QThread(self)
        self._ytdlp_worker = YtdlpUpdateWorker(force=manual)
        self._ytdlp_worker.moveToThread(self._ytdlp_thread)
        self._ytdlp_thread.started.connect(self._ytdlp_worker.run)
        self._ytdlp_worker.log.connect(self._log)
        self._ytdlp_worker.finished.connect(self._on_ytdlp_update_finished)
        self._ytdlp_worker.finished.connect(self._ytdlp_thread.quit)
        self._ytdlp_thread.finished.connect(self._cleanup_ytdlp_update)
        self._ytdlp_thread.start()

    @Slot(dict)
    def _on_ytdlp_update_finished(self, result: Dict[str, Any]) -> None:
        action = result.get("action")
        latest = result.get("latest") or result.get("version")
        if action == "installed":
            message = f"yt-dlp {latest} was installed for this user. Restart {APP_NAME} to use it."
            self._refresh_ytdlp_indicator(text=f"yt-dlp {latest} · restart to use")
            self._set_status(message, 15000)
            if self._ytdlp_manual:
                QMessageBox.information(
                    self, "yt-dlp updated",
                    message + "\n\nSettings ▸ Roll back returns to the copy that "
                    "was working before.",
                )
        elif action == "up-to-date":
            self._set_status("yt-dlp is up to date.", 6000)
            if self._ytdlp_manual:
                QMessageBox.information(
                    self, "yt-dlp is up to date", result.get("message") or ""
                )
        elif action == "blocked":
            if self._ytdlp_manual:
                QMessageBox.information(self, "yt-dlp update", result.get("message") or "")
        elif action in ("error", "none"):
            detail = result.get("error") or result.get("message") or "Unknown error"
            if self._ytdlp_manual:
                QMessageBox.warning(self, "yt-dlp update failed", detail)
            else:
                self._log(f"yt-dlp update check skipped: {detail}")
        self._log(f"yt-dlp: {result.get('message') or result.get('error') or action}")

    @Slot()
    def _cleanup_ytdlp_update(self) -> None:
        if self._ytdlp_worker:
            self._ytdlp_worker.deleteLater()
        if self._ytdlp_thread:
            self._ytdlp_thread.deleteLater()
        self._ytdlp_worker = None
        self._ytdlp_thread = None
        self.act_ytdlp_update.setEnabled(True)
        self.act_ytdlp_rollback.setEnabled(True)

    def _rollback_ytdlp(self) -> None:
        store = ytdlp_updater.default_store()
        has_previous = (store.previous / "yt_dlp" / "__init__.py").is_file()
        question = (
            "Restore the yt-dlp copy that was in use before the last update?"
            if has_previous
            else "Remove the downloaded yt-dlp and go back to the copy bundled with this app?"
        )
        reply = QMessageBox.question(
            self, "Roll back yt-dlp",
            question + "\n\nRestart the app afterwards.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        result = ytdlp_updater.rollback()
        if result.get("ok"):
            self._log(f"yt-dlp rollback: {result.get('message')}")
            self._refresh_ytdlp_indicator(text="yt-dlp · restart to apply")
            QMessageBox.information(
                self, "yt-dlp rolled back",
                f"{result.get('message')}\n\nRestart {APP_NAME} to apply it.",
            )
        else:
            QMessageBox.warning(
                self, "yt-dlp rollback",
                result.get("error") or "There is nothing to roll back.",
            )

    # ------------------------------------------------------------------ #
    # URL / analysis
    # ------------------------------------------------------------------ #
    @Slot()
    def _on_paste(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self.url_input.setText(text)
        else:
            self._set_hint("Clipboard is empty.", "Hint")

    @Slot(str)
    def _on_url_changed(self, text: str) -> None:
        if not text.strip():
            self._set_hint("", "")
            return
        ok, err = validate_url(text)
        if not ok:
            self._set_hint(err or "Invalid link.", "HintError")
            return
        kind = classify_url(text)
        if kind == KIND_PLAYLIST:
            self._set_hint("Playlist link — press Download to fetch the list.", "Hint")
        elif kind == KIND_VIDEO_IN_PLAYLIST:
            self._set_hint("Video in a playlist — press Download for this video.", "Hint")
        elif kind == KIND_VIDEO:
            self._set_hint("Ready to download.", "HintOk")
        else:
            self._set_hint(err or "Invalid link.", "HintError")

    def _set_hint(self, text: str, style: str) -> None:
        self.status_hint.setText(text)
        self.status_hint.setObjectName(style or "Hint")
        self.status_hint.style().unpolish(self.status_hint)
        self.status_hint.style().polish(self.status_hint)

    @Slot()
    def _on_start(self) -> None:
        if self._dl_thread is not None or self._analyze_thread is not None:
            return
        url = normalize_url(self.url_input.text())
        ok, err = validate_url(url)
        if not ok:
            QMessageBox.warning(self, "Invalid link", err or "Invalid link.")
            return

        if self._analysis is None or self._analysis_url != url:
            # Validate the destination before spending time analysing the link:
            # a read-only / missing output folder used to surface as a confusing
            # "Could not read the link" permission error during analysis.
            output_dir = self.output_edit_path()
            if output_dir:
                try:
                    ensure_dir(output_dir)
                except OSError as exc:
                    QMessageBox.critical(
                        self, "Download folder",
                        f"Cannot create the download folder:\n{output_dir}\n\n{exc}",
                    )
                    return
                if not is_writable_dir(output_dir):
                    QMessageBox.critical(
                        self, "Download folder",
                        f"The download folder is not writable:\n{output_dir}\n\n"
                        f"Choose a writable folder in Settings and try again.",
                    )
                    return
            self._pending_download = True
            self._start_analysis(url)
            return
        self._start_download(self._collect_tasks())

    def _start_analysis(self, url: str) -> None:
        self.btn_start.setEnabled(False)
        self.btn_start.setText("Preparing…")
        self._set_hint("Reading link…", "Hint")
        self._log(f"Analyzing URL: {url}")

        self._analyze_thread = QThread(self)
        self._analyze_worker = AnalyzeWorker(url, ffmpeg_status=self.ffmpeg)
        self._analyze_worker.moveToThread(self._analyze_thread)
        self._analyze_thread.started.connect(self._analyze_worker.run)
        self._analyze_worker.log.connect(self._log)
        self._analyze_worker.finished.connect(self._on_analysis_finished)
        self._analyze_worker.failed.connect(self._on_analysis_failed)
        self._analyze_worker.finished.connect(self._analyze_thread.quit)
        self._analyze_worker.failed.connect(self._analyze_thread.quit)
        self._analyze_thread.finished.connect(self._cleanup_analyze)
        self._analyze_thread.start()

    @Slot(dict)
    def _on_analysis_finished(self, payload: Dict[str, Any]) -> None:
        self._analysis = payload
        self._analysis_url = payload.get("url") or normalize_url(self.url_input.text())
        kind = payload.get("kind")
        self._formats = payload.get("formats") or []

        if kind == KIND_VIDEO:
            self._set_hint(f"{payload.get('title') or 'Video'}  •  "
                           f"{human_duration(payload.get('duration'))}", "HintOk")
        else:
            title = payload.get("playlist_title") or payload.get("title") or "Playlist"
            self._set_hint(f"{title}  •  {len(payload.get('entries') or [])} videos", "HintOk")

        self._populate_playlist(payload.get("entries") or [])
        self._download_playlist = False

        if self._formats and kind == KIND_VIDEO:
            self._reload_quality_combo(
                available_quality_options(self._formats, self.ffmpeg.usable),
                self.quality_combo.currentData() or QUALITY_BEST,
            )
        else:
            self._reload_quality_combo(
                default_quality_options(self.ffmpeg.usable),
                self.quality_combo.currentData() or QUALITY_BEST,
            )
        self._log("Analysis complete.")

        if self._pending_download:
            self._pending_download = False
            self._start_download(self._collect_tasks())

    @Slot(str)
    def _on_analysis_failed(self, message: str) -> None:
        self._pending_download = False
        self._set_hint(f"Could not read the link: {message}", "HintError")
        self._log(f"Analysis failed: {message}")
        self._update_button_states()

    @Slot()
    def _cleanup_analyze(self) -> None:
        if self._analyze_worker:
            self._analyze_worker.deleteLater()
        if self._analyze_thread:
            self._analyze_thread.deleteLater()
        self._analyze_worker = None
        self._analyze_thread = None
        self._update_button_states()

    # ------------------------------------------------------------------ #
    # Playlist list
    # ------------------------------------------------------------------ #
    def _populate_playlist(self, entries: List[Dict[str, Any]]) -> None:
        self._entries = list(entries)
        self.playlist_table.setRowCount(0)
        self.playlist_table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            available = bool(entry.get("available", True))
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked if available else Qt.CheckState.Unchecked)
            if not available:
                chk.setFlags(Qt.ItemFlag.NoItemFlags)
            self.playlist_table.setItem(row, COL_CHECK, chk)

            idx = QTableWidgetItem(str(entry.get("index", row + 1)))
            idx.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.playlist_table.setItem(row, COL_INDEX, idx)

            self.playlist_table.setItem(row, COL_TITLE, QTableWidgetItem(entry.get("title", "")))

            dur = QTableWidgetItem(human_duration(entry.get("duration")))
            dur.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.playlist_table.setItem(row, COL_DURATION, dur)

            status = QTableWidgetItem("—" if available else "Unavailable")
            status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if not available:
                status.setForeground(QColor(tokens()["danger"]))
                status.setToolTip(entry.get("reason", ""))
            self.playlist_table.setItem(row, COL_STATUS, status)

        has_entries = bool(entries)
        self._playlist_anim.set_shown(has_entries)
        self.lbl_playlist.setText(f"{len(entries)} VIDEOS")
        for btn in (self.btn_all, self.btn_none):
            btn.setEnabled(has_entries)

    @Slot()
    def _on_download_playlist(self) -> None:
        self._download_playlist = True
        self._start_download(self._collect_tasks())

    def _set_all_checks(self, checked: bool) -> None:
        for row, entry in enumerate(self._entries):
            if not entry.get("available", True):
                continue
            item = self.playlist_table.item(row, COL_CHECK)
            if item:
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def _checked_tasks(self) -> List[Dict[str, Any]]:
        tasks = []
        for row, entry in enumerate(self._entries):
            item = self.playlist_table.item(row, COL_CHECK)
            if item and item.checkState() == Qt.CheckState.Checked and entry.get("available", True):
                tasks.append({"url": entry["url"], "title": entry.get("title", ""),
                              "index": entry.get("index", row + 1)})
        return tasks

    # ------------------------------------------------------------------ #
    # Format / quality
    # ------------------------------------------------------------------ #
    def _is_audio_mode(self) -> bool:
        return self.format_seg.value() == "audio"

    @Slot()
    def _on_format_changed(self, *_args) -> None:
        audio = self._is_audio_mode()
        self.quality_combo.setEnabled(not audio)
        self.btn_audio.setEnabled(self.ffmpeg.usable)
        if audio and not self.ffmpeg.usable:
            self.format_seg.set_value("video", silent=True)
            self.settings_format_seg.set_value("video", silent=True)
            return
        self._on_quality_changed()

    def _reload_quality_combo(self, options: List[tuple], preferred: str) -> None:
        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        for key, label in options:
            self.quality_combo.addItem(label, key)
        idx = self.quality_combo.findData(preferred)
        self.quality_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.quality_combo.blockSignals(False)

    def _reload_settings_quality(self, options: List[tuple], preferred: str) -> None:
        self.settings_quality_combo.blockSignals(True)
        self.settings_quality_combo.clear()
        for key, label in options:
            self.settings_quality_combo.addItem(label, key)
        idx = self.settings_quality_combo.findData(preferred)
        self.settings_quality_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.settings_quality_combo.blockSignals(False)

    @Slot()
    def _on_quality_changed(self) -> None:
        if self._is_audio_mode():
            return
        if not self._analysis:
            return
        quality = self.quality_combo.currentData() or QUALITY_BEST
        if quality == QUALITY_BEST:
            return
        self._set_hint(f"Quality: {self.quality_combo.currentText()}", "Hint")

    def _current_quality(self) -> str:
        if self._is_audio_mode():
            return QUALITY_AUDIO_MP3
        return self.quality_combo.currentData() or QUALITY_BEST

    def _quality_label(self) -> str:
        if self._is_audio_mode():
            return "MP3"
        return self.quality_combo.currentText() or "Best"

    # ------------------------------------------------------------------ #
    # Output folder
    # ------------------------------------------------------------------ #
    @Slot()
    def _on_browse(self) -> None:
        start = self.output_edit_path() or str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "Select download folder", start)
        if path:
            self.settings.set("output_dir", path)
            self.settings.save()
            self._update_saved_label()

    @Slot()
    def _open_output_folder(self) -> None:
        path = self.output_edit_path()
        if not path:
            QMessageBox.information(self, "No folder", "Choose a download folder first.")
            return
        self._open_folder(path)

    def _open_folder(self, path: str) -> None:
        try:
            ensure_dir(path)
        except OSError as exc:
            QMessageBox.warning(self, "Cannot open folder", str(exc))
            return
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - user chosen path
        else:
            import subprocess

            subprocess.Popen(["xdg-open", path])

    def _open_logs_folder(self) -> None:
        log_dir = Path(__file__).resolve().parent.parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(log_dir))  # noqa: S606
        else:
            import subprocess

            subprocess.Popen(["xdg-open", str(log_dir)])

    def _show_about(self) -> None:
        self._goto_page(4)

    # ------------------------------------------------------------------ #
    # Button state
    # ------------------------------------------------------------------ #
    def _update_button_states(self) -> None:
        downloading = self._dl_thread is not None
        preparing = self._analyze_thread is not None
        self.btn_start.setEnabled(not downloading and not preparing)
        self.btn_start.setText("Downloading…" if downloading else "Download")
        self.btn_cancel.setVisible(downloading)
        self.btn_cancel.setEnabled(downloading)
        self.btn_paste.setEnabled(not downloading and not preparing)
        self.url_input.setEnabled(not downloading)

    def _collect_tasks(self) -> List[Dict[str, Any]]:
        analysis = self._analysis or {}
        kind = analysis.get("kind")
        video_task = {
            "url": analysis.get("url") or normalize_url(self.url_input.text()),
            "title": analysis.get("title", ""),
            "index": None,
        }
        if kind == KIND_VIDEO:
            return [video_task]
        if kind == KIND_VIDEO_IN_PLAYLIST and not self._download_playlist:
            return [video_task]
        if self._entries:
            tasks = self._checked_tasks()
            if tasks:
                return tasks
        return [video_task] if analysis.get("url") else []

    # ------------------------------------------------------------------ #
    # Download lifecycle
    # ------------------------------------------------------------------ #
    def _new_download_row(self, title: str, meta: str) -> DownloadRow:
        row = DownloadRow(title, meta)
        row.cancel_clicked.connect(self._on_cancel)
        row.open_clicked.connect(lambda r=row: self._open_download_row(r))
        self._download_rows.append(row)
        self.downloads_list.addWidget(row)
        self._refresh_downloads_empty()
        return row

    def _start_download(self, tasks: List[Dict[str, Any]]) -> None:
        if self._dl_thread is not None:
            return
        output_dir = self.output_edit_path()
        if not output_dir:
            QMessageBox.warning(self, "Download folder", "Please choose a download folder.")
            return
        try:
            ensure_dir(output_dir)
        except OSError as exc:
            QMessageBox.critical(self, "Download folder", f"Cannot create folder:\n{exc}")
            return
        if not is_writable_dir(output_dir):
            QMessageBox.critical(self, "Download folder", "The download folder is not writable.")
            return
        if not tasks:
            QMessageBox.information(self, "Nothing to download",
                                    "There are no downloadable videos in this link.")
            return

        quality = self._current_quality()
        if quality == QUALITY_AUDIO_MP3 and not self.ffmpeg.usable:
            QMessageBox.warning(self, "FFmpeg required",
                                "MP3 conversion requires FFmpeg, which was not detected.")
            return

        analysis = self._analysis or {}
        playlist_title = analysis.get("playlist_title") or analysis.get("title") or ""
        number_files = len(tasks) > 1

        payload = {
            "tasks": tasks,
            "output_dir": output_dir,
            "quality": quality,
            "make_playlist_folder": self.chk_playlist_folder.isChecked() and number_files,
            "playlist_title": playlist_title,
            "skip_existing": self.chk_skip_existing.isChecked(),
            "retries": int(self.settings.get("retries", 3)),
            "concurrent_fragments": int(self.settings.get("concurrent_fragments", 2)),
            "embed_metadata": bool(self.settings.get("embed_metadata", True)),
            "embed_thumbnail": bool(self.settings.get("embed_thumbnail", False)),
            "number_files": number_files,
            "ffmpeg_status": self.ffmpeg,
        }

        self._total_tasks = len(tasks)
        self._finished_tasks = 0
        self._counts = {"completed": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        self._row_by_key = {}
        self._auto_opened = False

        meta = f"{'MP3' if self._is_audio_mode() else 'MP4'} · {self._quality_label()}"
        for task in tasks:
            title = task.get("title") or "Video"
            row = self._new_download_row(title, meta)
            key = str(task.get("index")) if task.get("index") is not None else title
            self._row_by_key[key] = row
            self._row_by_key.setdefault(title, row)

        self._set_bar(0)
        self.lbl_current.setText("Starting…")
        self.lbl_stats.setText("")
        self._progress_anim.set_shown(True)
        self._goto_page(1)
        self._log("=" * 60)
        self._log(f"Starting download: {self._total_tasks} item(s), quality "
                  f"'{quality}', output '{output_dir}'")

        self._dl_thread = QThread(self)
        self._dl_worker = DownloadWorker(payload)
        self._dl_worker.moveToThread(self._dl_thread)
        self._dl_thread.started.connect(self._dl_worker.run)
        self._dl_worker.log.connect(self._log)
        self._dl_worker.progress.connect(self._on_progress)
        self._dl_worker.postproc.connect(self._on_postproc)
        self._dl_worker.video_done.connect(self._on_video_done)
        self._dl_worker.finished.connect(self._on_download_finished)
        self._dl_worker.failed.connect(self._on_download_failed)
        self._dl_worker.finished.connect(self._dl_thread.quit)
        self._dl_worker.failed.connect(self._dl_thread.quit)
        self._dl_thread.finished.connect(self._cleanup_download)
        self._dl_thread.start()
        self._update_button_states()
        self._set_status("Downloading…")

    def _active_row(self) -> Optional[DownloadRow]:
        for row in self._download_rows:
            if getattr(row, "_state", "") in ("queued", "active"):
                return row
        return self._download_rows[-1] if self._download_rows else None

    @Slot(dict)
    def _on_progress(self, payload: Dict[str, Any]) -> None:
        percent = payload.get("percent")
        if payload.get("title"):
            self.lbl_current.setText(payload["title"])
        if percent is not None:
            self._set_bar(int(max(0.0, min(1.0, percent)) * 1000))
        parts = []
        downloaded = payload.get("downloaded_bytes") or 0
        total = payload.get("total_bytes")
        if downloaded:
            parts.append(f"{human_bytes(downloaded)} / {human_bytes(total) if total else '?'}")
        if payload.get("speed"):
            parts.append(f"{human_bytes(payload['speed'])}/s")
        if payload.get("eta") is not None:
            parts.append(f"{human_duration(payload['eta'])} left")
        if self._total_tasks > 1:
            parts.insert(0, f"{self._finished_tasks + 1} of {self._total_tasks}")
        stats = "   •   ".join(parts)
        self.lbl_stats.setText(stats)

        row = self._active_row()
        if row is not None and percent is not None:
            row.set_progress(float(percent), stats)
        if payload.get("title"):
            self._active_title = payload["title"]

    @Slot(dict)
    def _on_postproc(self, payload: Dict[str, Any]) -> None:
        pp = payload.get("postprocessor") or ""
        status = payload.get("status") or ""
        if pp and status:
            self.lbl_stats.setText(f"{status}: {pp}")

    @Slot(dict)
    def _on_video_done(self, result: Dict[str, Any]) -> None:
        status = result.get("status")
        if status in self._counts:
            self._counts[status] += 1
        self._finished_tasks += 1

        row = self._row_for_result(result)
        if row is not None:
            if status == STATUS_COMPLETED:
                row.file_path = result.get("filepath") or ""
                size = result.get("filesize") or 0
                row.set_status("Completed", "ok", f"{human_bytes(size)} · {self._quality_label()}")
                self._record_history(result)
                self._maybe_auto_open(row.file_path)
            elif status == STATUS_SKIPPED:
                row.file_path = result.get("filepath") or ""
                row.set_status("Skipped", "muted", "Already in your folder")
                self._record_history(result)
                self._maybe_auto_open(row.file_path)
            elif status == STATUS_FAILED:
                row.set_status("Failed", "bad", (result.get("error") or "")[:120])
            else:
                row.set_status("Cancelled", "muted", "")

        self._update_row_status(result)
        if self._total_tasks:
            self._set_bar(int(self._finished_tasks / self._total_tasks * 1000))

    def _row_for_result(self, result: Dict[str, Any]) -> Optional[DownloadRow]:
        index = result.get("index")
        title = result.get("title") or ""
        if index is not None:
            row = self._row_by_key.get(str(index))
            if row is not None:
                return row
        if title:
            return self._row_by_key.get(title)
        return None

    def _record_history(self, result: Dict[str, Any]) -> None:
        title = result.get("title") or "Video"
        path = result.get("filepath") or ""
        size = result.get("filesize") or 0
        ext = Path(path).suffix.lstrip(".").upper() if path else (
            "MP3" if self._is_audio_mode() else "MP4")
        meta = f"{human_bytes(size)} · {ext} · {self._quality_label()}"
        self._history.add(title, path, size, meta)
        self._refresh_history()

    def _update_row_status(self, result: Dict[str, Any]) -> None:
        index = result.get("index")
        title = result.get("title")
        for row, entry in enumerate(self._entries):
            match = (index is not None and entry.get("index") == index) or \
                    (title and entry.get("title") == title)
            if match:
                labels = {
                    STATUS_COMPLETED: ("Done", tokens()["success"]),
                    STATUS_SKIPPED: ("Skipped", tokens()["muted"]),
                    STATUS_FAILED: ("Failed", tokens()["danger"]),
                    "cancelled": ("Cancelled", tokens()["warn"]),
                }
                text, color = labels.get(result.get("status"), ("—", tokens()["muted"]))
                item = self.playlist_table.item(row, COL_STATUS)
                if item:
                    item.setText(text)
                    item.setForeground(QColor(color))
                break

    @Slot(dict)
    def _on_download_finished(self, summary: Dict[str, Any]) -> None:
        self._last_summary = summary
        completed = summary.get("completed", 0)
        skipped = summary.get("skipped", 0)
        failed = summary.get("failed", 0)
        cancelled = summary.get("cancelled", 0)
        elapsed = summary.get("elapsed", 0)

        parts = []
        if completed:
            parts.append(f"{completed} downloaded")
        if skipped:
            parts.append(f"{skipped} already existed")
        if failed:
            parts.append(f"{failed} failed")
        if cancelled:
            parts.append(f"{cancelled} cancelled")
        text = ", ".join(parts) or "Nothing downloaded"
        self._set_hint(f"{text}  •  {human_duration(elapsed)}", "HintError" if failed else "HintOk")
        self.lbl_current.setText("Finished")
        self._set_bar(1000)
        self.lbl_stats.setText("")
        self._log("-" * 60)
        self._log(f"Summary: {completed} completed, {skipped} skipped, "
                  f"{failed} failed, {cancelled} cancelled in {human_duration(elapsed)}.")
        for r in summary.get("results", []):
            if r.get("status") == STATUS_FAILED:
                self._log(f"  FAILED: {r.get('title')} — {r.get('error')}")
        self._set_status("Finished.", 6000)
        self._set_bar(1000)
        self._update_button_states()
        self._refresh_downloads_empty()

        if failed and not cancelled:
            self._show_download_errors(summary)
        self._toast(text, "ok" if completed and not failed else ("bad" if failed else "info"))

    def _show_download_errors(self, summary: Dict[str, Any]) -> None:
        headline, message, hint = failure_report(summary)
        DetailsDialog(self, headline=headline, message=message, hint=hint).exec()

    @Slot(str)
    def _on_download_failed(self, message: str) -> None:
        self._log(f"Download job failed: {message}")
        self._set_hint(f"Download failed: {message}", "HintError")
        self._set_status("Failed.")
        self._update_button_states()
        DetailsDialog(
            self,
            headline="Download failed",
            message=message,
            hint="Settings ▸ Open logs folder keeps the full yt-dlp log.",
        ).exec()

    @Slot()
    def _cleanup_download(self) -> None:
        if self._dl_worker:
            self._dl_worker.deleteLater()
        if self._dl_thread:
            self._dl_thread.deleteLater()
        self._dl_worker = None
        self._dl_thread = None
        self._update_button_states()

    @Slot()
    def _on_cancel(self) -> None:
        if self._dl_worker is not None:
            self._log("Cancellation requested…")
            self.btn_cancel.setEnabled(False)
            self._set_status("Cancelling…")
            self._dl_worker.cancel()

    # ------------------------------------------------------------------ #
    # Logging / shutdown
    # ------------------------------------------------------------------ #
    @Slot(str)
    def _log(self, message: str) -> None:
        from datetime import datetime

        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{stamp}] {message}")

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._apply_dark_titlebar(current_theme() == "dark")
        if getattr(self, "_intro_played", False):
            return
        self._intro_played = True
        if not self._animations_enabled():
            return
        central = self.centralWidget()
        if central is None:
            return
        effect = QGraphicsOpacityEffect(central)
        central.setGraphicsEffect(effect)
        intro = QPropertyAnimation(effect, b"opacity", self)
        intro.setDuration(320)
        intro.setStartValue(0.0)
        intro.setEndValue(1.0)
        intro.setEasingCurve(QEasingCurve.Type.OutCubic)
        intro.finished.connect(lambda: central.setGraphicsEffect(None))
        self._intro_anim = intro
        intro.start()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._dl_thread is not None:
            reply = QMessageBox.question(
                self, "Download in progress",
                "A download is running. Cancel it and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            if self._dl_worker:
                self._dl_worker.cancel()
            if self._dl_thread is not None:
                self._dl_thread.quit()
                self._dl_thread.wait(15000)
        if self._analyze_thread is not None:
            self._analyze_thread.quit()
            self._analyze_thread.wait(5000)
        if self._ytdlp_thread is not None:
            self._ytdlp_thread.quit()
            self._ytdlp_thread.wait(3000)
        self._save_settings()
        event.accept()

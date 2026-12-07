from __future__ import annotations

import hashlib
import logging
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QApplication,
    QVBoxLayout,
    QWidget,
)
from pynput import mouse

from config import (
    AUTO_HIDE_SECONDS,
    CLIPBOARD_DEBOUNCE_MS,
    CLIPBOARD_RETRY_COUNT,
    CLIPBOARD_RETRY_DELAY_MS,
    OVERLAY_OFFSET_PX,
)
from core.evaluator import evaluate_item
from core.parser import parse_clipboard
from data.database import Database
from data.trade_catalog import TradeCatalog
from models.item import EvaluationResult

if TYPE_CHECKING:
    from data.game_data import GameDataRegistry

logger = logging.getLogger(__name__)


class OverlayWindow(QWidget):
    force_refresh_requested = Signal()
    polling_toggled = Signal()
    clicked_outside = Signal()  # <--- SIGNAL FOR SAFE THREADING

    def __init__(self, db: Database, registry: GameDataRegistry | None = None) -> None:
        super().__init__()
        self.db = db
        self.registry = registry
        self.catalog = TradeCatalog()
        self.is_interactive = False

        self._last_hash: str = ""
        self._last_process_time: float = 0.0
        self._retry_count: int = 0

        self._setup_ui()
        self._setup_timers()
        self._set_passive_mode()

        QApplication.clipboard().dataChanged.connect(self._on_clipboard_change)

        # Connect the signal to the safe main-thread hide function
        self.clicked_outside.connect(self._check_and_hide, Qt.ConnectionType.QueuedConnection)

        self.mouse_listener = mouse.Listener(on_click=self._on_mouse_click)
        self.mouse_listener.start()

        self.hide()

    def enterEvent(self, event) -> None:
        self.auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self.is_interactive:
            self.auto_hide_timer.start(AUTO_HIDE_SECONDS * 1000)
        super().leaveEvent(event)

    def _on_mouse_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        """Runs on pynput thread. Just emits a signal."""
        if pressed and button == mouse.Button.left and self.isVisible():
            self.clicked_outside.emit()

    def _check_and_hide(self) -> None:
        """Runs on the main Qt thread. Safe to call QCursor.pos()."""
        pos = QCursor.pos()
        local_pos = self.mapFromGlobal(pos)
        # If click is outside the window frame, hide it
        if not self.rect().contains(local_pos):
            self.hide()

    def stop_listener(self) -> None:
        if self.mouse_listener:
            self.mouse_listener.stop()

    # ------------------------------------------------------------------ #
    # Rest of the UI Setup remains the same
    # ------------------------------------------------------------------ #
    def _setup_ui(self) -> None:
        self.setFixedWidth(380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        self.header_label = QLabel("Item Name")
        self.header_label.setObjectName("header")
        self.header_label.setWordWrap(True)

        self.verdict_label = QLabel("VERDICT")
        self.verdict_label.setObjectName("verdict")

        self.badges_label = QLabel("")
        self.badges_label.setObjectName("badges")
        self.badges_label.setWordWrap(True)

        self.reasoning_label = QLabel("")
        self.reasoning_label.setObjectName("reasoning")
        self.reasoning_label.setWordWrap(True)

        self.controls_layout = QHBoxLayout()
        self.btn_refresh = QPushButton("Force Refresh")
        self.btn_polling = QPushButton("Polling: ON")
        self.btn_close = QPushButton("Close")

        self.btn_refresh.clicked.connect(self.force_refresh_requested.emit)
        self.btn_polling.clicked.connect(self.polling_toggled.emit)
        self.btn_close.clicked.connect(self.hide)

        self.controls_layout.addWidget(self.btn_refresh)
        self.controls_layout.addWidget(self.btn_polling)
        self.controls_layout.addWidget(self.btn_close)

        layout.addWidget(self.header_label)
        layout.addWidget(self.verdict_label)
        layout.addWidget(self.badges_label)
        layout.addWidget(self.reasoning_label)
        layout.addLayout(self.controls_layout)

        self._apply_styles()

    def _apply_styles(self) -> None:
        self.setStyleSheet("""
            QWidget { background-color: rgba(20, 20, 20, 230); color: #e0e0e0; font-family: 'Segoe UI', Arial, sans-serif; border-radius: 6px; }
            QLabel#header { font-size: 16px; font-weight: bold; color: #ffffff; }
            QLabel#verdict { font-size: 22px; font-weight: bold; color: #4ade80; }
            QLabel#badges { font-size: 14px; color: #fbbf24; }
            QLabel#reasoning { font-size: 13px; color: #a1a1aa; }
            QPushButton { background-color: #3f3f46; border: 1px solid #52525b; padding: 6px; border-radius: 4px; color: white; }
            QPushButton:hover { background-color: #52525b; }
        """)

    def _setup_timers(self) -> None:
        self.auto_hide_timer = QTimer(self)
        self.auto_hide_timer.setSingleShot(True)
        self.auto_hide_timer.timeout.connect(self.hide)

    def _base_flags(self) -> Qt.WindowType:
        return (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )

    def _set_passive_mode(self) -> None:
        self.is_interactive = False
        flags = (
            self._base_flags()
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setWindowFlags(flags)
        self.btn_refresh.hide()
        self.btn_polling.hide()
        self.btn_close.hide()
        self.setStyleSheet(self.styleSheet().replace("border: 2px solid #c9a050;", ""))
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        self._position_near_cursor()
        self.auto_hide_timer.start(AUTO_HIDE_SECONDS * 1000)

    def _set_interactive_mode(self) -> None:
        self.is_interactive = True
        self.auto_hide_timer.stop()
        flags = self._base_flags() | Qt.WindowType.WindowDoesNotAcceptFocus
        self.setWindowFlags(flags)
        self.btn_refresh.show()
        self.btn_polling.show()
        self.btn_close.show()
        self.setStyleSheet(
            self.styleSheet()
            + " QWidget { border: 2px solid #c9a050; } QPushButton { border: 1px solid #52525b; }"
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.show()

    def toggle_pin(self) -> None:
        if self.is_interactive:
            self._set_passive_mode()
        else:
            self._set_interactive_mode()

    def _position_near_cursor(self) -> None:
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = max(geo.left(), min(pos.x() + OVERLAY_OFFSET_PX[0], geo.right() - self.width()))
        y = max(geo.top(), min(pos.y() + OVERLAY_OFFSET_PX[1], geo.bottom() - self.height()))
        self.move(x, y)

    def _on_clipboard_change(self) -> None:
        self._retry_count = 0
        QTimer.singleShot(CLIPBOARD_RETRY_DELAY_MS, self._try_read_clipboard)

    def _try_read_clipboard(self) -> None:
        try:
            text = QApplication.clipboard().text()
        except Exception:
            text = ""

        if not text:
            if self._retry_count < CLIPBOARD_RETRY_COUNT:
                self._retry_count += 1
                QTimer.singleShot(CLIPBOARD_RETRY_DELAY_MS, self._try_read_clipboard)
            return

        text_hash = hashlib.md5(text.encode("utf-8")).hexdigest()
        now = time.time()
        if text_hash == self._last_hash and (now - self._last_process_time) * 1000 < CLIPBOARD_DEBOUNCE_MS:
            return
        self._last_hash = text_hash
        self._last_process_time = now
        self._process_text(text)

    def _process_text(self, text: str) -> None:
        try:
            parsed = parse_clipboard(text, self.catalog, self.registry)
            if not parsed:
                return

            eval_res = evaluate_item(parsed, self.db, self.catalog, self.registry)

            # SAFETY NET
            if not eval_res:
                logger.error("Evaluator returned None! Check evaluator.py.")
                return

            self._update_ui(parsed.name or parsed.base_type, eval_res)
            self._set_passive_mode()
        except Exception as e:
            logger.exception(f"CRASH: {e}")

    def _update_ui(self, name: str, res: EvaluationResult) -> None:
        self.header_label.setText(
            f"{name} ({res.open_prefixes if res.open_prefixes is not None else '?'}"
            f"P/{res.open_suffixes if res.open_suffixes is not None else '?'}S)"
        )
        self.verdict_label.setText(f"{res.verdict_emoji} {res.verdict}")
        if res.badges:
            self.badges_label.setText(" | ".join(res.badges))
            self.badges_label.show()
        else:
            self.badges_label.hide()
        self.reasoning_label.setText("\n".join(f"• {r}" for r in res.reasoning))
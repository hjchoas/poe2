from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QStyle, QMessageBox
from pynput import keyboard

from config import APP_VERSION, GITHUB_REPO, HOTKEY_TOGGLE_PIN, setup_logging
from core.updater import check_for_updates, download_and_apply_update
from data.database import Database
from data.meta_provider import get_meta_provider
from data.price_sync import sync_poe2_prices
from ui.overlay import OverlayWindow

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# QThread Worker for Meta Fetching & Pricing
# --------------------------------------------------------------------------- #
class MetaFetchThread(QThread):
    fetch_completed = Signal(bool)

    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.provider = get_meta_provider()

    def run(self) -> None:
        try:
            # 1. Fetch Meta Snapshot (for Rares)
            logger.info("Fetching latest meta snapshot...")
            snapshot = self.provider.fetch_snapshot()
            self.db.insert_snapshot(snapshot)
            logger.info(f"Meta snapshot inserted from {snapshot.source}")
            
            # 2. Fetch poe.ninja Prices (for Uniques/Currency)
            logger.info("Syncing poe.ninja Economy API...")
            sync_poe2_prices(self.db)
            
            self.fetch_completed.emit(True)
        except Exception as e:
            logger.error(f"Failed to fetch meta snapshot or prices: {e}")
            self.fetch_completed.emit(False)

# --------------------------------------------------------------------------- #
# QThread Worker for GitHub Release Update Check
# --------------------------------------------------------------------------- #
class UpdateCheckThread(QThread):
    update_found = Signal(dict)

    def run(self) -> None:
        release_data = check_for_updates(APP_VERSION, GITHUB_REPO)
        if release_data:
            self.update_found.emit(release_data)

# --------------------------------------------------------------------------- #
# pynput -> Qt Bridge
# --------------------------------------------------------------------------- #
class HotkeyBridge(QObject):
    toggle_pin_signal = Signal()

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        self.listener: keyboard.GlobalHotKeys | None = None

    def start(self) -> None:
        try:
            self.listener = keyboard.GlobalHotKeys({
                HOTKEY_TOGGLE_PIN: self._trigger_toggle
            })
            self.listener.start()
            logger.info(f"Global hotkey bound: {HOTKEY_TOGGLE_PIN}")
        except Exception as e:
            logger.error(f"Failed to start hotkey listener: {e}")

    def _trigger_toggle(self) -> None:
        self.toggle_pin_signal.emit()

    def stop(self) -> None:
        if self.listener:
            self.listener.stop()
            logger.info("Hotkey listener stopped.")

# --------------------------------------------------------------------------- #
# Main App Controller
# --------------------------------------------------------------------------- #
class AppController(QObject):
    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        
        # DB & Data
        self.db = Database()
        self.provider = get_meta_provider()
        
        if self.db.get_latest_snapshot_id() is None:
            self.provider.seed_initial_history(self.db)

        # UI (Overlay)
        self.overlay = OverlayWindow(self.db)
        
        # UI (System Tray)
        self.setup_tray_icon()

        # Threading & Guards
        self.fetch_thread: MetaFetchThread | None = None
        self.update_thread: UpdateCheckThread | None = None
        self.is_refreshing = False
        self.is_polling_active = True

        # Hotkeys
        self.hotkey_bridge = HotkeyBridge(app)
        self.hotkey_bridge.toggle_pin_signal.connect(
            self._on_toggle_pin, type=Qt.ConnectionType.QueuedConnection
        )
        self.hotkey_bridge.start()

        # Connect UI buttons
        self.overlay.force_refresh_requested.connect(self._on_force_refresh)
        self.overlay.polling_toggled.connect(self._on_toggle_polling)

        # Polling Timer (Strictly set to 3 hours)
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._on_force_refresh)
        self.poll_timer.start(3 * 60 * 60 * 1000) # 3 hours in ms
        
        # Trigger a fetch immediately on startup
        self._on_force_refresh()
        self._check_elevation()

        # Check for updates in the background
        self.update_thread = UpdateCheckThread(self)
        self.update_thread.update_found.connect(self._prompt_update)
        self.update_thread.finished.connect(self._on_update_thread_finished)
        self.update_thread.start()

    def setup_tray_icon(self) -> None:
        self.tray_icon = QSystemTrayIcon(self.app)
        
        # Use a default icon if you don't have a custom .ico file
        icon = self.app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("PoE 2 Smart Item Evaluator")

        menu = QMenu()
        
        action_pin = QAction("Toggle Overlay Pin (Ctrl+Shift+P)", self.app)
        action_pin.triggered.connect(self._on_toggle_pin)
        
        action_quit = QAction("Quit", self.app)
        action_quit.triggered.connect(self.app.quit)

        menu.addAction(action_pin)
        menu.addSeparator()
        menu.addAction(action_quit)
        
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.show()

    def _check_elevation(self) -> None:
        if sys.platform == "win32":
            try:
                is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
                if not is_admin:
                    logger.warning("Process is NOT elevated. Global hotkeys will not fire if PoE 2 runs as Administrator.")
            except Exception:
                pass

    @Slot()
    def _on_toggle_pin(self) -> None:
        self.overlay.toggle_pin()

    @Slot()
    def _on_force_refresh(self) -> None:
        if self.is_refreshing:
            return
        self.is_refreshing = True
        self.fetch_thread = MetaFetchThread(self.db)
        self.fetch_thread.fetch_completed.connect(self._on_fetch_completed)
        self.fetch_thread.start()

    @Slot(bool)
    def _on_fetch_completed(self, success: bool) -> None:
        self.is_refreshing = False
        if self.fetch_thread:
            self.fetch_thread.deleteLater()
            self.fetch_thread = None

    @Slot()
    def _on_update_thread_finished(self) -> None:
        if self.update_thread:
            self.update_thread.deleteLater()
            self.update_thread = None

    @Slot(dict)
    def _prompt_update(self, release_data: dict) -> None:
        tag = release_data.get("tag_name", "New Version")
        assets = release_data.get("assets", [])
        exe_asset = next(
            (a for a in assets if isinstance(a, dict) and str(a.get("name", "")).endswith(".exe")),
            None,
        )

        if not exe_asset or not exe_asset.get("browser_download_url"):
            return

        # Change these two lines in _prompt_update:
        msg = QMessageBox()
        msg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint) # Force it to the front
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle("Update Available")
        msg.setText(f"A new version of PoE 2 Evaluator ({tag}) is available!")
        msg.setInformativeText("Would you like to download and install it now?")
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

        if msg.exec() == QMessageBox.StandardButton.Yes:
            self.overlay.header_label.setText("Downloading Update...")
            self.overlay.verdict_label.setText("⌛ PLEASE WAIT")
            self.overlay.show()

            if download_and_apply_update(exe_asset["browser_download_url"], exe_asset["name"]):
                self.app.quit()
            else:
                QMessageBox.critical(self.overlay, "Error", "Failed to download update.")
                self.overlay.hide()

    @Slot()
    def _on_toggle_polling(self) -> None:
        self.is_polling_active = not self.is_polling_active
        if self.is_polling_active:
            self.poll_timer.start(3 * 60 * 60 * 1000)
            self.overlay.btn_polling.setText("Polling: ON")
        else:
            self.poll_timer.stop()
            self.overlay.btn_polling.setText("Polling: OFF")

    def cleanup(self) -> None:
        logger.info("Shutting down application...")
        self.hotkey_bridge.stop()
        self.overlay.stop_listener()  # <--- ADD THIS LINE
        if self.fetch_thread and self.fetch_thread.isRunning():
            self.fetch_thread.quit()
            self.fetch_thread.wait(3000)
        if self.update_thread and self.update_thread.isRunning():
            self.update_thread.quit()
            self.update_thread.wait(3000)
        self.poll_timer.stop()

def main() -> None:
    setup_logging()
    logger.info("Starting PoE 2 Smart Item Evaluator...")
    
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    
    controller = AppController(app)
    app.aboutToQuit.connect(controller.cleanup)
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
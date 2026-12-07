from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QStyle, QMessageBox
from pynput import keyboard

from config import APP_VERSION, GITHUB_REPO, HOTKEY_TOGGLE_PIN, resource_path, setup_logging
from core.updater import check_for_updates, download_and_apply_update
from data.database import Database
from data.game_data import GameDataRegistry
from data.meta_provider import get_meta_provider
from data.price_sync import sync_poe2_prices
from ui.overlay import OverlayWindow

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# QThread Workers
# --------------------------------------------------------------------------- #
class MetaFetchThread(QThread):
    fetch_completed = Signal(bool)

    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.provider = get_meta_provider()

    def run(self) -> None:
        try:
            snapshot = self.provider.fetch_snapshot()
            self.db.insert_snapshot(snapshot)
            sync_poe2_prices(self.db)
            self.fetch_completed.emit(True)
        except Exception as e:
            logger.error(f"Failed to fetch meta snapshot or prices: {e}")
            self.fetch_completed.emit(False)

class UpdateCheckThread(QThread):
    update_found = Signal(dict)

    def run(self) -> None:
        release_data = check_for_updates(APP_VERSION, GITHUB_REPO)
        if release_data:
            self.update_found.emit(release_data)

class UpdateDownloadThread(QThread):
    progress_updated = Signal(int, int)
    download_completed = Signal(bool)

    def __init__(self, asset_url: str, asset_name: str) -> None:
        super().__init__()
        self.asset_url = asset_url
        self.asset_name = asset_name

    def run(self) -> None:
        def callback(current: int, total: int) -> None:
            self.progress_updated.emit(current, total)
            
        success = download_and_apply_update(self.asset_url, self.asset_name, callback)
        self.download_completed.emit(success)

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
        
        self.db = Database()
        self.registry = GameDataRegistry(resource_path("data"))
        self.provider = get_meta_provider()
        
        if self.db.get_latest_snapshot_id() is None:
            self.provider.seed_initial_history(self.db)

        self.overlay = OverlayWindow(self.db, self.registry)
        self.setup_tray_icon()

        self.fetch_thread: MetaFetchThread | None = None
        self.update_check_thread: UpdateCheckThread | None = None
        self.update_dl_thread: UpdateDownloadThread | None = None
        self.is_refreshing = False
        self.is_polling_active = True

        self.hotkey_bridge = HotkeyBridge(app)
        self.hotkey_bridge.toggle_pin_signal.connect(
            self._on_toggle_pin, type=Qt.ConnectionType.QueuedConnection
        )
        self.hotkey_bridge.start()

        self.overlay.force_refresh_requested.connect(self._on_force_refresh)
        self.overlay.polling_toggled.connect(self._on_toggle_polling)

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._on_force_refresh)
        self.poll_timer.start(3 * 60 * 60 * 1000)
        
        self._on_force_refresh()
        self._check_elevation()

        # Check for updates
        self.update_check_thread = UpdateCheckThread(self)
        self.update_check_thread.update_found.connect(self._prompt_update)
        self.update_check_thread.start()

    def setup_tray_icon(self) -> None:
        self.tray_icon = QSystemTrayIcon(self.app)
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
                if ctypes.windll.shell32.IsUserAnAdmin() == 0:
                    logger.warning("Process is NOT elevated.")
            except Exception:
                pass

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

        # Force QMessageBox to the front
        msg = QMessageBox()
        msg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle("Update Available")
        msg.setText(f"A new version of PoE 2 Evaluator ({tag}) is available!")
        msg.setInformativeText("Would you like to download and install it now?")
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

        if msg.exec() == QMessageBox.StandardButton.Yes:
            # Prepare overlay to show progress
            self.overlay.header_label.setText("Downloading Update (0%)")
            self.overlay.verdict_label.setText("⌛ PLEASE WAIT")
            self.overlay.badges_label.setText("")
            self.overlay.reasoning_label.setText("Downloading new version...")
            
            # Make overlay interactive so it doesn't disappear during download
            self.overlay._set_interactive_mode()
            self.overlay.show()

            # Start the background download
            self.update_dl_thread = UpdateDownloadThread(exe_asset["browser_download_url"], exe_asset["name"])
            self.update_dl_thread.progress_updated.connect(self._on_download_progress)
            self.update_dl_thread.download_completed.connect(self._on_download_completed)
            self.update_dl_thread.start()

    @Slot(int, int)
    def _on_download_progress(self, downloaded: int, total: int) -> None:
        if total > 0:
            pct = int((downloaded / total) * 100)
            self.overlay.header_label.setText(f"Downloading Update ({pct}%)")
            
            # Update reasoning text with MBs
            mb_dl = downloaded / (1024 * 1024)
            mb_total = total / (1024 * 1024)
            self.overlay.reasoning_label.setText(f"Downloaded: {mb_dl:.1f} MB / {mb_total:.1f} MB")
        else:
            self.overlay.header_label.setText("Downloading Update...")

    @Slot(bool)
    def _on_download_completed(self, success: bool) -> None:
        if success:
            self.overlay.header_label.setText("Update Ready")
            self.overlay.verdict_label.setText("🔄 RESTARTING")
            self.app.quit() # This triggers the .bat script
        else:
            QMessageBox.critical(self.overlay, "Update Error", "Failed to download the update.")
            self.overlay.hide()

    @Slot()
    def _on_toggle_pin(self) -> None:
        self.overlay.toggle_pin()

    @Slot()
    def _on_force_refresh(self) -> None:
        if self.is_refreshing: return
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
        self.overlay.stop_listener()
        if self.fetch_thread and self.fetch_thread.isRunning():
            self.fetch_thread.quit()
            self.fetch_thread.wait(3000)
        if self.update_check_thread and self.update_check_thread.isRunning():
            self.update_check_thread.quit()
            self.update_check_thread.wait(3000)
        if self.update_dl_thread and self.update_dl_thread.isRunning():
            self.update_dl_thread.quit()
            self.update_dl_thread.wait(3000)
        self.poll_timer.stop()

def main() -> None:
    setup_logging()
    logger.info(f"Starting PoE 2 Smart Item Evaluator v{APP_VERSION}...")
    
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    
    controller = AppController(app)
    app.aboutToQuit.connect(controller.cleanup)
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
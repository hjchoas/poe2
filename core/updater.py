from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

import httpx

logger = logging.getLogger(__name__)

def check_for_updates(current_version: str, repo: str) -> dict | None:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {"User-Agent": "PoE2-Evaluator-Updater"}
    
    try:
        with httpx.Client(headers=headers, timeout=10.0) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                logger.warning(f"Update check returned HTTP {resp.status_code}")
                return None
                
            data = resp.json()
            raw_tag = data.get("tag_name", "")
            latest_version = raw_tag.lstrip("v") 
            
            logger.info(f"Update check: Current={current_version}, Latest={latest_version}")
            
            if latest_version and latest_version != current_version:
                try:
                    if tuple(map(int, latest_version.split('.'))) > tuple(map(int, current_version.split('.'))):
                        return data
                except ValueError:
                    logger.warning(f"Could not parse version numbers for comparison. Tag: {raw_tag}")
                    return None
                    
    except Exception as e:
        logger.error(f"Update check failed: {e}")
        
    return None


def download_and_apply_update(
    asset_url: str, 
    asset_name: str, 
    progress_callback: Callable[[int, int], None] | None = None
) -> bool:
    current_exe = Path(sys.executable).resolve()
    
    if not getattr(sys, 'frozen', False):
        logger.warning("Auto-update is disabled when running from source.")
        return False
        
    try:
        temp_exe = current_exe.parent / "update_pending.exe"
        
        logger.info(f"Downloading update from {asset_url}...")
        with httpx.Client(follow_redirects=True, timeout=60.0) as client:
            with client.stream("GET", asset_url) as response:
                response.raise_for_status()
                total_bytes = int(response.headers.get("content-length", 0))
                downloaded_bytes = 0
                
                with open(temp_exe, "wb") as f:
                    for chunk in response.iter_bytes(chunk_size=8192):
                        f.write(chunk)
                        downloaded_bytes += len(chunk)
                        if progress_callback:
                            progress_callback(downloaded_bytes, total_bytes)
        
        # Create a clean environment for the new process
        # This removes the PyInstaller variables that cause the _PYI error
        clean_env = os.environ.copy()
        for var in ["_PYI_APPLICATION_HOME_DIR", "_PYI_ARCHIVE_FILE", "_PYI_PARENT_PROCESS_LEVEL", "_MEIPASS2"]:
            clean_env.pop(var, None)

        # Create a PowerShell script to swap the files and launch the new app
        # It waits 2 seconds for the current process to fully exit and release the file lock
        swap_script = (
            f"Start-Sleep -Seconds 2; "
            f"Remove-Item -Path '{current_exe}' -Force; "
            f"Rename-Item -Path '{temp_exe}' -NewName '{current_exe.name}' -Force; "
            f"Start-Process -FilePath '{current_exe}' -WindowStyle Hidden"
        )
        
        logger.info("Applying update and restarting...")
        subprocess.Popen(
            ["powershell.exe", "-WindowStyle", "Hidden", "-Command", swap_script],
            env=clean_env,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        return True
        
    except Exception as e:
        logger.error(f"Failed to download/apply update: {e}")
        return False
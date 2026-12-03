from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

def check_for_updates(current_version: str, repo: str) -> dict | None:
    """
    Returns the release JSON if a new version is found, otherwise None.
    """
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {"User-Agent": "PoE2-Evaluator-Updater"}
    
    try:
        with httpx.Client(headers=headers, timeout=10.0) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return None
                
            data = resp.json()
            latest_version = data.get("tag_name", "").lstrip("v") # e.g. 'v1.0.1' -> '1.0.1'
            
            # Simple semantic version comparison (e.g., 1.0.1 > 1.0.0)
            if latest_version and latest_version != current_version:
                # Check if current is actually older
                if tuple(map(int, latest_version.split('.'))) > tuple(map(int, current_version.split('.'))):
                    return data
    except Exception as e:
        logger.error(f"Update check failed: {e}")
        
    return None


def download_and_apply_update(asset_url: str, asset_name: str) -> bool:
    """
    Downloads the new .exe and executes a batch script to swap the files.
    """
    current_exe = Path(sys.executable).resolve()
    
    if not getattr(sys, 'frozen', False):
        logger.warning("Auto-update is disabled when running from source (python main.py).")
        return False
        
    try:
        # 1. Download the new exe to the current directory as a temp file
        temp_exe = current_exe.parent / "update_pending.exe"
        
        logger.info(f"Downloading update from {asset_url}...")
        with httpx.Client(follow_redirects=True, timeout=60.0) as client:
            with client.stream("GET", asset_url) as response:
                response.raise_for_status()
                with open(temp_exe, "wb") as f:
                    for chunk in response.iter_bytes():
                        f.write(chunk)
                        
        # 2. Create the swap script
        # The script waits, deletes the old exe, renames the temp exe, starts it, and deletes itself.
        bat_path = current_exe.parent / "updater.bat"
        bat_content = f"""@echo off
timeout /t 2 /nobreak >nul
del "{current_exe.name}"
rename "{temp_exe.name}" "{current_exe.name}"
start "" "{current_exe.name}"
del "%~f0"
"""
        bat_path.write_text(bat_content, encoding="utf-8")
        
        # 3. Launch the swap script and exit the current app
        logger.info("Applying update and restarting...")
        subprocess.Popen([str(bat_path)], shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return True
        
    except Exception as e:
        logger.error(f"Failed to download/apply update: {e}")
        return False
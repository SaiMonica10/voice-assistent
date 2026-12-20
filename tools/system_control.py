"""
tools/system_control.py — control the Mac JARVIS runs on: apps, URLs,
screenshots, battery. Registered only on macOS.
"""

import os
import re
import subprocess
import sys
import webbrowser
from typing import Annotated

from core.tools import tool

_on_mac = lambda: sys.platform == "darwin"  # noqa: E731

# Friendly name → app name as it appears in /Applications
APP_MAP = {
    "chrome": "Google Chrome", "safari": "Safari", "firefox": "Firefox", "brave": "Brave Browser",
    "vscode": "Visual Studio Code", "vs code": "Visual Studio Code", "terminal": "Terminal",
    "iterm": "iTerm", "xcode": "Xcode",
    "notion": "Notion", "obsidian": "Obsidian", "slack": "Slack", "discord": "Discord",
    "zoom": "zoom.us", "teams": "Microsoft Teams", "spotify": "Spotify", "music": "Music",
    "finder": "Finder", "calculator": "Calculator", "calendar": "Calendar", "reminders": "Reminders",
    "notes": "Notes", "settings": "System Settings", "activity monitor": "Activity Monitor",
}


@tool("Open an application on the Mac by name, e.g. 'chrome', 'vscode', 'spotify'.", enabled=_on_mac)
def open_app(app_name: Annotated[str, "App to open."]) -> str:
    candidates = dict.fromkeys([APP_MAP.get(app_name.lower().strip(), app_name), app_name])
    for name in candidates:
        result = subprocess.run(["open", "-a", name], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            return f"Opened {name}."
    return f"Couldn't find an app called '{app_name}'. Known names: {', '.join(sorted(APP_MAP))}."


@tool("Open a website in the default browser.", enabled=_on_mac, confirm="open {url} in your browser")
def open_url(url: Annotated[str, "URL to open, e.g. 'github.com'."]) -> str:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    webbrowser.open(url)
    return f"Opened {url}."


@tool("Take a screenshot of the screen and save it to the Desktop.", enabled=_on_mac)
def take_screenshot() -> str:
    path = os.path.expanduser("~/Desktop/jarvis_screenshot.png")
    subprocess.run(["screencapture", "-x", path], check=True, timeout=5)   # -x: no shutter sound
    return "Screenshot saved to Desktop/jarvis_screenshot.png."


@tool("Get the Mac's battery level and charging state.", enabled=_on_mac)
def get_system_info() -> str:
    output = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3).stdout
    pct = re.search(r"(\d+)%", output)
    state = re.search(r"\d+%;\s*([\w ]+?);", output)
    if not pct:
        return "Couldn't read the battery (desktop Mac without one?)."
    return f"Battery at {pct.group(1)}%, {state.group(1) if state else 'status unknown'}."

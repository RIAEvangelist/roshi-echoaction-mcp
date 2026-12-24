"""Native chromeless desktop app launcher, PWA manifest/SW, and local app installer for Roshi's EchoAction.

Implements Roshi Ecosystem Rule 12:
  - Prefers launching an already-installed local PWA or Roshi Local Desktop App shortcut first.
  - Otherwise launches Edge/Chrome/Brave in chromeless ``--app=<url>`` mode (1120x840 centered).
  - Serves a real PWA Web App Manifest (``/manifest.webmanifest``), Service Worker (``/sw.js``),
    and local app install status/install/dismiss endpoints persisted in
    ``~/.roshi-echoaction-mcp/app_install.json``.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

from . import CANONICAL_HOSTNAME, CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_NAME
from .hosting import default_state_dir

APP_NAME = SERVICE_NAME
APP_SHORT_NAME = "EchoAction"
APP_DESCRIPTION = "Nonpartisan, human-directed local-first civic participation hub & Follow the Echo vault."
_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
DEFAULT_LOGO_PATH = _ASSETS_DIR / "logo.png"

_LOCK = threading.Lock()

SERVICE_WORKER_JS = """/* Roshi's EchoAction — Local PWA Service Worker */
self.addEventListener('install', (event) => {
  self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  event.respondWith(fetch(event.request));
});
"""


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def app_install_state_path(state_dir: Path | str | None = None) -> Path:
    base = Path(state_dir).expanduser().resolve() if state_dir else default_state_dir()
    return base / "app_install.json"


def load_app_install_state(state_dir: Path | str | None = None) -> dict[str, Any]:
    path = app_install_state_path(state_dir)
    with _LOCK:
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}


def save_app_install_state(data: dict[str, Any], state_dir: Path | str | None = None) -> dict[str, Any]:
    path = app_install_state_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload["updated_at"] = _now_iso()
    tmp = path.with_suffix(f".json.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return payload


def dismiss_app_install_prompt(state_dir: Path | str | None = None) -> dict[str, Any]:
    cur = load_app_install_state(state_dir)
    cur["dismissed"] = True
    cur["dismissed_at"] = _now_iso()
    save_app_install_state(cur, state_dir=state_dir)
    return get_app_status(state_dir=state_dir)


def find_app_mode_browser() -> str | None:
    """Locate Edge, Chrome, or Brave for chromeless --app mode."""
    candidates: list[str] = []
    if sys.platform == "win32":
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        candidates.extend(
            [
                rf"{pf86}\Microsoft\Edge\Application\msedge.exe",
                rf"{pf}\Microsoft\Edge\Application\msedge.exe",
                rf"{pf}\Google\Chrome\Application\chrome.exe",
                rf"{pf86}\Google\Chrome\Application\chrome.exe",
                rf"{local}\Google\Chrome\Application\chrome.exe",
                rf"{pf}\BraveSoftware\Brave-Browser\Application\brave.exe",
            ]
        )
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            ]
        )
    else:
        for cmd in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser", "brave-browser"):
            found = shutil.which(cmd)
            if found:
                candidates.append(found)
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


def png_to_ico(png_path: Path, ico_path: Path) -> Path | None:
    if not png_path.exists():
        return None
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image  # type: ignore[import-not-found]

        with Image.open(png_path) as img:
            img.convert("RGBA").save(
                ico_path,
                format="ICO",
                sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
            )
        return ico_path
    except Exception:
        pass
    try:
        png_bytes = png_path.read_bytes()
        if len(png_bytes) < 24 or png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        w, h = struct.unpack(">II", png_bytes[16:24])
        wb = 0 if w >= 256 else max(1, int(w))
        hb = 0 if h >= 256 else max(1, int(h))
        icon_dir = struct.pack("<HHH", 0, 1, 1)
        entry = struct.pack("<BBBBHHII", wb, hb, 0, 0, 1, 32, len(png_bytes), 22)
        ico_path.write_bytes(icon_dir + entry + png_bytes)
        return ico_path
    except Exception:
        return None


def find_installed_local_app(state_dir: Path | str | None = None) -> dict[str, Any] | None:
    """Detect installed local PWA or Roshi EchoAction desktop shortcut."""
    state = load_app_install_state(state_dir)
    for key in ("start_menu_shortcut", "desktop_shortcut", "app_path"):
        p = str(state.get(key) or "").strip()
        if p and Path(p).exists():
            return {"kind": "roshi_shortcut", "path": p}

    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", ""))
        search_dirs = [
            appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Chrome Apps",
            appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Edge Apps",
            Path.home() / "Desktop",
        ]
        targets = {_normalize(APP_NAME), _normalize(APP_SHORT_NAME), "roshiechoaction"}
        for d in search_dirs:
            if not d.exists():
                continue
            for lnk in d.glob("*.lnk"):
                if _normalize(lnk.stem) in targets:
                    return {"kind": "installed_pwa_or_lnk", "path": str(lnk)}
    return None


def get_app_status(state_dir: Path | str | None = None) -> dict[str, Any]:
    installed = find_installed_local_app(state_dir)
    state = load_app_install_state(state_dir)
    return {
        "app_name": APP_NAME,
        "short_name": APP_SHORT_NAME,
        "canonical_url": CANONICAL_URL,
        "canonical_hostname": CANONICAL_HOSTNAME,
        "installed": bool(installed),
        "installed_entry": installed,
        "dismissed": bool(state.get("dismissed", False)),
        "should_prompt_install": (not bool(installed)) and (not bool(state.get("dismissed", False))),
        "browser_available": bool(find_app_mode_browser()),
    }


def install_local_desktop_app(
    *,
    state_dir: Path | str | None = None,
    url: str = CANONICAL_URL,
    create_desktop_shortcut: bool = True,
) -> dict[str, Any]:
    """Create an OS-native local desktop app shortcut (Windows .lnk + .ico, Linux .desktop)."""
    browser = find_app_mode_browser()
    base = Path(state_dir).expanduser().resolve() if state_dir else default_state_dir()
    base.mkdir(parents=True, exist_ok=True)
    ico = png_to_ico(DEFAULT_LOGO_PATH, base / "echoaction.ico")
    created: dict[str, Any] = {"installed_at": _now_iso(), "url": url, "browser": browser or ""}

    if sys.platform == "win32" and browser:
        appdata = Path(os.environ.get("APPDATA", ""))
        start_lnk = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"
        targets = [("start_menu_shortcut", start_lnk)]
        if create_desktop_shortcut:
            targets.append(("desktop_shortcut", Path.home() / "Desktop" / f"{APP_NAME}.lnk"))
        for key, lnk_path in targets:
            lnk_path.parent.mkdir(parents=True, exist_ok=True)
            ps = (
                "$ws = New-Object -ComObject WScript.Shell; "
                f"$sc = $ws.CreateShortcut('{str(lnk_path)}'); "
                f"$sc.TargetPath = '{browser}'; "
                f"$sc.Arguments = '--app={url} --window-size=1120,840'; "
                f"$sc.Description = '{APP_DESCRIPTION}'; "
                + (f"$sc.IconLocation = '{str(ico)},0'; " if ico else "")
                + "$sc.Save()"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False, capture_output=True)
            if lnk_path.exists():
                created[key] = str(lnk_path)
    elif sys.platform.startswith("linux") and browser:
        desk = Path.home() / ".local" / "share" / "applications" / "roshi-echoaction.desktop"
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text(
            "\n".join(
                [
                    "[Desktop Entry]",
                    "Type=Application",
                    f"Name={APP_NAME}",
                    f"Comment={APP_DESCRIPTION}",
                    f"Exec={browser} --app={url} --window-size=1120,840",
                    f"Icon={DEFAULT_LOGO_PATH}",
                    "Terminal=false",
                    "Categories=Utility;Network;",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        created["app_path"] = str(desk)

    save_app_install_state(created, state_dir=state_dir)
    return get_app_status(state_dir=state_dir)


def build_web_manifest() -> dict[str, Any]:
    return {
        "name": APP_NAME,
        "short_name": APP_SHORT_NAME,
        "description": APP_DESCRIPTION,
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#08101c",
        "theme_color": "#08101c",
        "icons": [
            {"src": "/assets/logo.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
    }


def open_dashboard_app(
    *,
    url: str = CANONICAL_URL,
    fallback_port: int = DEFAULT_DASHBOARD_PORT,
    state_dir: Path | str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Open Roshi's EchoAction as a standalone desktop app, preferring installed local PWA first."""
    installed = find_installed_local_app(state_dir)
    browser = find_app_mode_browser()
    target_url = url or CANONICAL_URL

    if dry_run:
        return {
            "dry_run": True,
            "canonical_url": CANONICAL_URL,
            "launch_mode": "installed_pwa" if installed else ("chromeless_app" if browser else "default_browser"),
            "installed_entry": installed,
            "browser": browser,
        }

    if installed and sys.platform == "win32":
        os.startfile(installed["path"])  # type: ignore[attr-defined]
        return {"launched": True, "launch_mode": "installed_pwa", "path": installed["path"], "canonical_url": CANONICAL_URL}

    if browser:
        kwargs: dict[str, Any] = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        subprocess.Popen([browser, f"--app={target_url}", "--window-size=1120,840"], **kwargs)
        return {"launched": True, "launch_mode": "chromeless_app", "browser": browser, "canonical_url": CANONICAL_URL}

    webbrowser.open(target_url)
    return {"launched": True, "launch_mode": "default_browser", "canonical_url": CANONICAL_URL}

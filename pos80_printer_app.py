#!/usr/bin/env python3
"""
POS80C Printer Tool for macOS
Native macOS app window (pywebview / WKWebView) with a website-style UI.
USB is the default connection mode.
"""

import os
import subprocess
import sys
import threading
import time

if "--cups-backend" in sys.argv:
    import cups_backend
    cups_backend.main()
    sys.exit(0)

if getattr(sys, "frozen", False):
    RESOURCE_DIR = sys._MEIPASS
    CONFIG_DIR = os.path.expanduser("~/Library/Application Support/POS80C Printer Tool")
else:
    RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))
    CONFIG_DIR = RESOURCE_DIR

os.makedirs(CONFIG_DIR, exist_ok=True)
os.environ["POS80C_CONFIG_PATH"] = os.path.join(CONFIG_DIR, "printer_config.json")

import webview  # noqa: E402

import driver_installer  # noqa: E402
import updater  # noqa: E402
import tsc_label_driver  # noqa: E402
import tsc_driver_installer  # noqa: E402
from printer_driver import (  # noqa: E402
    PrinterDriver,
    load_config,
    save_config,
    list_cups_printers,
    list_serial_ports,
    list_usb_printer_ports,
)

WEB_DIR = os.path.join(RESOURCE_DIR, "web")

_cfg = load_config()
if _cfg.get("connection_type") in ("", None):
    _cfg["connection_type"] = "usb"
if not os.path.exists(os.environ["POS80C_CONFIG_PATH"]):
    save_config(_cfg)


def _driver(config: dict) -> PrinterDriver:
    cfg = load_config()
    cfg.update(config or {})
    return PrinterDriver(cfg)


def _run_action(payload: dict) -> str:
    action = payload.get("action", "")
    driver = _driver(payload.get("config") or {})

    if action == "connect":
        return driver.connect()
    if action == "test_page":
        return driver.print_test_page()
    if action == "print_text":
        return driver.print_text(
            payload.get("text", ""),
            cut=bool(payload.get("cut", True)),
            open_drawer=bool(payload.get("open_drawer", False)),
        )
    if action == "cut":
        return driver.cut_paper()
    if action == "drawer":
        return driver.open_cash_drawer()
    if action == "print_image":
        return driver.print_image(payload.get("image_path", ""), cut=bool(payload.get("cut", True)))
    raise RuntimeError(f"Unknown action: {action}")


def _run_label_action(payload: dict) -> str:
    action = payload.get("action", "")
    if action == "print_label":
        cfg = load_config()
        cfg.update(payload.get("config") or {})
        return tsc_label_driver.print_label(cfg, payload.get("objects") or [])
    if action == "preview_label":
        cfg = payload.get("config") or {}
        data = tsc_label_driver.build_tspl(cfg, payload.get("objects") or [])
        return data.decode("utf-8", errors="replace")
    raise RuntimeError(f"Unknown label action: {action}")


class PrinterApi:
    def __init__(self):
        self._window = None

    def bind_window(self, window):
        self._window = window

    def get_config(self) -> dict:
        return {"ok": True, "config": load_config()}

    def save_config(self, config: dict) -> dict:
        cfg = load_config()
        cfg.update(config or {})
        save_config(cfg)
        return {"ok": True, "message": "Configuration saved."}

    def get_ports(self) -> dict:
        return {
            "ok": True,
            "usb": list_usb_printer_ports(),
            "serial": list_serial_ports(),
            "cups": list_cups_printers(),
        }

    def run_action(self, payload: dict) -> dict:
        try:
            message = _run_action(payload or {})
            return {"ok": True, "message": message}
        except Exception as e:
            return {"ok": False, "error": str(e) or type(e).__name__}

    def run_label_action(self, payload: dict) -> dict:
        try:
            message = _run_label_action(payload or {})
            return {"ok": True, "message": message}
        except Exception as e:
            return {"ok": False, "error": str(e) or type(e).__name__}

    def get_tsc_driver_status(self) -> dict:
        try:
            return tsc_driver_installer.get_status()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def install_tsc_driver(self, config: dict) -> dict:
        try:
            return tsc_driver_installer.install_driver(config or {})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def uninstall_tsc_driver(self) -> dict:
        try:
            return tsc_driver_installer.uninstall_driver()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pick_image(self) -> dict:
        if self._window is None:
            return {"ok": False, "error": "Window not ready."}
        try:
            files = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("Image files (*.png;*.jpg;*.jpeg;*.bmp;*.gif)", "All files (*.*)"),
            )
            if not files:
                return {"ok": True, "path": None}
            return {"ok": True, "path": files[0]}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_folder(self) -> dict:
        try:
            folder = CONFIG_DIR if getattr(sys, "frozen", False) else RESOURCE_DIR
            subprocess.run(["open", folder], check=False)
            return {"ok": True, "message": "Opened config folder."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_driver_status(self) -> dict:
        try:
            return driver_installer.get_status()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def install_driver(self, config: dict) -> dict:
        try:
            return driver_installer.install_driver(config or {})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def uninstall_driver(self) -> dict:
        try:
            return driver_installer.uninstall_driver()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_system_printers(self) -> dict:
        try:
            subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.printfax"], check=False)
            return {"ok": True, "message": "Opened Printers & Scanners."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_url(self, url: str) -> dict:
        target = str(url or "").strip()
        if not (target.startswith("https://") or target.startswith("http://")):
            return {"ok": False, "error": "Unsupported URL."}
        try:
            subprocess.run(["open", target], check=False)
            return {"ok": True, "message": f"Opened {target}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_version(self) -> dict:
        return {
            "ok": True,
            "version": updater.CURRENT_VERSION,
            "update_channel": updater.UPDATE_CHANNEL,
            "repo": updater.get_update_repo(),
            "copyright": "© 2026 @earsokchan",
            "website": "https://www.earsokchan.dev",
        }

    def check_update(self, repo: str = None) -> dict:
        try:
            return updater.check_update(repo)
        except Exception as e:
            return {"ok": True, "update_available": False, "error": str(e)}

    def apply_update(self, download_url: str) -> dict:
        try:
            result = updater.apply_update(download_url)
            if result.get("ok") and self._window is not None:
                def _quit_soon():
                    time.sleep(0.8)
                    try:
                        self._window.destroy()
                    except Exception:
                        pass
                    os._exit(0)
                threading.Thread(target=_quit_soon, daemon=True).start()
            return result
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def set_update_repo(self, repo: str) -> dict:
        try:
            return updater.set_update_repo(repo)
        except Exception as e:
            return {"ok": False, "error": str(e)}


def main():
    api = PrinterApi()
    web_cache_key = f"{updater.CURRENT_VERSION}-{updater.BUILD_COMMIT}"
    web_url = os.path.join(WEB_DIR, "index.html") + "?v=" + web_cache_key
    window = webview.create_window(
        "POS 80C",
        url=web_url,
        js_api=api,
        width=1100,
        height=780,
        min_size=(880, 640),
        background_color="#f5f6f8",
    )
    api.bind_window(window)
    webview.start(http_server=True)


if __name__ == "__main__":
    main()

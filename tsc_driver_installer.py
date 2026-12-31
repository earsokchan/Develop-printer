#!/usr/bin/env python3
"""Install/uninstall a native macOS CUPS raw queue for TSC TTP-244."""

import os
import shlex
import subprocess
import tempfile

PRINTER_NAME = "TSC_TTP244"
PRINTER_DISPLAY_NAME = "TSC TTP-244"
USB_BACKEND = "/usr/libexec/cups/backend/usb"


def _run(cmd, timeout=15):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except Exception as exc:
        return 1, "", str(exc)


def _cups_device_uris() -> dict:
    rc, out, _ = _run(["lpstat", "-v"])
    result = {}
    if rc == 0:
        for line in out.splitlines():
            if ": " in line:
                left, uri = line.split(": ", 1)
                if left.startswith("device for "):
                    result[left[len("device for "):].strip()] = uri.strip()
    return result


def _find_native_usb_uri(config: dict) -> str:
    if not os.path.exists(USB_BACKEND):
        return ""
    rc, out, _ = _run([USB_BACKEND], timeout=10)
    if rc != 0 or not out:
        return ""
    entries = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("direct usb://"):
            continue
        try:
            parts = shlex.split(line)
        except Exception:
            parts = line.split()
        if len(parts) >= 2 and parts[1].startswith("usb://"):
            entries.append((parts[1], line.lower()))

    target_port = str(config.get("usb_port") or "").strip()
    serial = ""
    if target_port and target_port != "USBxx":
        try:
            from printer_driver import list_usb_printer_ports
            for device in list_usb_printer_ports():
                if device.get("port") == target_port:
                    serial = str(device.get("serial_num") or "").strip().lower()
                    break
        except Exception:
            pass
    if serial:
        for uri, raw in entries:
            if serial in uri.lower() or serial in raw:
                return uri

    for uri, raw in entries:
        if "ttp-244" in raw or "ttp244" in raw or "tsc" in raw:
            return uri
    if len(entries) == 1:
        return entries[0][0]
    return ""


def _device_uri(config: dict) -> str:
    mode = str(config.get("connection_type") or "usb").lower()
    if mode == "network":
        ip = str(config.get("network_ip") or "").strip()
        port = str(config.get("network_port") or "9100").strip() or "9100"
        if not ip:
            raise RuntimeError("Set the TTP-244 network IP address.")
        return f"socket://{ip}:{port}"
    if mode == "usb":
        uri = _find_native_usb_uri(config)
        if not uri:
            raise RuntimeError(
                "No native CUPS USB URI found for TTP-244. Connect the printer, "
                "select its USB port in Printer Setup, and try again."
            )
        return uri
    if mode == "cups":
        queue = str(config.get("cups_printer_name") or "").strip()
        if not queue:
            raise RuntimeError("Select an existing CUPS queue for TTP-244.")
        rc, out, _ = _run(["lpstat", "-p", queue])
        if rc != 0:
            raise RuntimeError(f"CUPS queue '{queue}' was not found.")
        return ""
    raise RuntimeError(f"Unsupported TTP-244 setup mode: {mode}")


def _run_admin(script: str):
    fd, path = tempfile.mkstemp(prefix="tsc_ttp244_", suffix=".sh")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(script)
        os.chmod(path, 0o700)
        escaped = path.replace("\\", "\\\\").replace('"', '\\"')
        rc, out, err = _run(
            ["osascript", "-e", f'do shell script "{escaped}" with administrator privileges'],
            timeout=180,
        )
        if rc != 0:
            if "User canceled" in err or "-128" in err:
                raise RuntimeError("Administrator password prompt was canceled.")
            raise RuntimeError(err or out or "TTP-244 CUPS setup failed.")
        return out or "TTP-244 CUPS raw queue installed."
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def get_status() -> dict:
    rc, out, _ = _run(["lpstat", "-p", PRINTER_NAME])
    uris = _cups_device_uris()
    queue = str(uris.get(PRINTER_NAME) or "").strip()
    return {
        "ok": True,
        "printer_name": PRINTER_NAME,
        "display_name": PRINTER_DISPLAY_NAME,
        "installed": rc == 0,
        "device_uri": queue,
        "queue_ready": rc == 0 and "enabled" in out.lower(),
    }


def install_driver(config: dict) -> dict:
    uri = _device_uri(config or {})
    if str((config or {}).get("connection_type") or "usb").lower() == "cups":
        queue = str((config or {}).get("cups_printer_name") or "").strip()
        return {"ok": True, "message": f"Existing CUPS queue '{queue}' is ready for TTP-244."}

    script = f"""#!/bin/sh
set -e
lpadmin -x "{PRINTER_NAME}" 2>/dev/null || true
lpadmin -p "{PRINTER_NAME}" -D "{PRINTER_DISPLAY_NAME}" -E -v "{uri}" -m raw \\
  -o printer-error-policy=abort-job -o printer-is-shared=false -L "TSC TTP-244 Label Printer"
cupsaccept "{PRINTER_NAME}"
cupsenable "{PRINTER_NAME}"
lpadmin -p "{PRINTER_NAME}" -E
launchctl kickstart -k system/org.cups.cupsd 2>/dev/null || launchctl stop org.cups.cupsd 2>/dev/null || true
"""
    _run_admin(script)
    return {"ok": True, "message": f"TTP-244 CUPS raw queue installed ({PRINTER_NAME} → {uri})."}


def uninstall_driver() -> dict:
    script = f"""#!/bin/sh
set -e
lpadmin -x "{PRINTER_NAME}" 2>/dev/null || true
"""
    _run_admin(script)
    return {"ok": True, "message": "TSC TTP-244 CUPS raw queue removed."}

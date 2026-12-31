#!/usr/bin/env python3
"""Installs/uninstalls the POS 80C macOS CUPS driver (PPD, raster filter, custom backend)."""

import os
import subprocess
import tempfile

PRINTER_NAME = "POS_80C"
PRINTER_DISPLAY_NAME = "POS 80C"
PPD_NAME = "POS80C-XP80.ppd"
BACKEND_NAME = "pos80c"

PPD_PATH = f"/Library/Printers/PPDs/Contents/Resources/{PPD_NAME}"
FILTER_NAME = "rastertopos80c"
FILTER_PATH = f"/usr/libexec/cups/filter/{FILTER_NAME}"
BACKEND_PATH = f"/usr/libexec/cups/backend/{BACKEND_NAME}"


def _resource_dir() -> str:
    import sys
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def driver_dir() -> str:
    return os.path.join(_resource_dir(), "assets", "driver")


def app_executable() -> str:
    import sys
    if getattr(sys, "frozen", False):
        return sys.executable
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "pos80_printer_app.py")


def _run(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as e:
        return 1, "", str(e)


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


def _backend_installed_for_uri(uri: str) -> bool:
    if uri.startswith("usb://"):
        return os.path.exists("/usr/libexec/cups/backend/usb")
    if uri.startswith("socket://"):
        return os.path.exists("/usr/libexec/cups/backend/socket")
    if uri.startswith(f"{BACKEND_NAME}://"):
        return os.path.exists(BACKEND_PATH)
    return os.path.exists("/usr/libexec/cups/backend/usb") or os.path.exists(BACKEND_PATH)


def get_status() -> dict:
    from printer_driver import list_cups_printers
    printers = list_cups_printers()
    uris = _cups_device_uris()
    device_uri = uris.get(PRINTER_NAME, "")
    return {
        "ok": True,
        "printer_name": PRINTER_NAME,
        "display_name": PRINTER_DISPLAY_NAME,
        "cups_printers": printers,
        "installed": PRINTER_NAME in printers,
        "device_uri": device_uri,
        "ppd_installed": os.path.exists(PPD_PATH),
        "filter_installed": os.path.exists(FILTER_PATH),
        "backend_installed": _backend_installed_for_uri(device_uri),
        "using_legacy_backend": device_uri.startswith(f"{BACKEND_NAME}://"),
    }


def _find_native_cups_usb_uri(config: dict) -> str:
    """Discover a native macOS CUPS usb:// URI matching the selected printer."""
    usb_backend = "/usr/libexec/cups/backend/usb"
    if not os.path.exists(usb_backend):
        return ""

    rc, out, _ = _run([usb_backend], timeout=10)
    if rc != 0 or not out:
        return ""

    import shlex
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

    if not entries:
        return ""

    # 1. Exact serial number match against the selected USB port
    target_port = str(config.get("usb_port", "")).strip()
    serial = ""
    if target_port and target_port != "USBxx":
        try:
            from printer_driver import list_usb_printer_ports
            for d in list_usb_printer_ports():
                if d.get("port") == target_port:
                    serial = str(d.get("serial_num") or "").strip().lower()
                    break
        except Exception:
            pass
    if serial:
        for uri, raw in entries:
            if serial in uri.lower() or serial in raw:
                return uri

    # 2. Match POS / thermal receipt printer keywords
    keywords = ("pos-80", "pos80", "80c", "xprinter", "esc/pos", "receipt", "thermal")
    for uri, raw in entries:
        if any(k in raw for k in keywords):
            return uri

    # 3. Single USB printer attached
    if len(entries) == 1:
        return entries[0][0]
    return ""


def _device_uri_for_config(config: dict) -> str:
    mode = config.get("connection_type", "usb")
    if mode == "network":
        ip = str(config.get("network_ip", "192.168.1.100")).strip()
        port = str(config.get("network_port", "9100")).strip() or "9100"
        return f"socket://{ip}:{port}"
    if mode == "usb":
        native_usb = _find_native_cups_usb_uri(config)
        if native_usb:
            return native_usb
        port = str(config.get("usb_port", "USBxx")).strip() or "USBxx"
        vid = str(config.get("usb_vendor_id", "")).strip()
        pid = str(config.get("usb_product_id", "")).strip()
        if vid and pid:
            from urllib.parse import urlencode
            return f"{BACKEND_NAME}://{port}?{urlencode({'vid': vid, 'pid': pid})}"
        return f"{BACKEND_NAME}://{port}"
    return f"{BACKEND_NAME}://USB1"


def _run_admin(script: str):
    """Run a shell script with macOS administrator privileges (native password dialog)."""
    fd, path = tempfile.mkstemp(prefix="pos80c_", suffix=".sh")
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
            raise RuntimeError(err or out or "Driver installation failed.")
        return out or "Driver installed successfully."
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def install_driver(config: dict) -> dict:
    res = driver_dir()
    exe = app_executable()
    uri = _device_uri_for_config(config)

    if not os.path.exists(os.path.join(res, PPD_NAME)):
        raise RuntimeError("Bundled POS 80C PPD is missing.")
    if not os.path.exists(os.path.join(res, FILTER_NAME)):
        raise RuntimeError("Bundled POS 80C raster filter (rastertopos80c) is missing.")

    if uri.startswith(f"{BACKEND_NAME}://"):
        backend_block = f"""cat > "{BACKEND_PATH}" <<'EOF'
#!/bin/sh
exec "{exe}" --cups-backend "$@"
EOF
chown root:wheel "{BACKEND_PATH}"
chmod 700 "{BACKEND_PATH}"
"""
    else:
        backend_block = f'rm -f "{BACKEND_PATH}"\n'

    script = f"""#!/bin/sh
set -e
RES="{res}"
mkdir -p /Library/Printers/PPDs/Contents/Resources
mkdir -p /usr/libexec/cups/filter
mkdir -p /usr/libexec/cups/backend
cp "$RES/{PPD_NAME}" "{PPD_PATH}"
chown root:admin "{PPD_PATH}"
chmod 644 "{PPD_PATH}"
xattr -c "{PPD_PATH}" 2>/dev/null || true
cp "$RES/{FILTER_NAME}" "{FILTER_PATH}"
chown root:wheel "{FILTER_PATH}"
chmod 755 "{FILTER_PATH}"
xattr -c "{FILTER_PATH}" 2>/dev/null || true
{backend_block}# Remove stale jobs/queues (including old space-named queue) to avoid paused/broken state
cancel -a "{PRINTER_NAME}" 2>/dev/null || true
cancel -a "{PRINTER_DISPLAY_NAME}" 2>/dev/null || true
lpadmin -x "{PRINTER_NAME}" 2>/dev/null || true
lpadmin -x "{PRINTER_DISPLAY_NAME}" 2>/dev/null || true
lpadmin -p "{PRINTER_NAME}" -D "{PRINTER_DISPLAY_NAME}" -E -v "{uri}" -P "{PPD_PATH}" \\
  -o PageSize=X72MMY210MM -o printer-error-policy=abort-job -o printer-is-shared=false -L "POS 80C Thermal Receipt Printer"
cupsaccept "{PRINTER_NAME}"
cupsenable "{PRINTER_NAME}"
lpadmin -p "{PRINTER_NAME}" -E
launchctl kickstart -k system/org.cups.cupsd 2>/dev/null || launchctl stop org.cups.cupsd 2>/dev/null || true
"""
    _run_admin(script)
    return {"ok": True, "message": f"{PRINTER_DISPLAY_NAME} driver installed ({PRINTER_NAME} → {uri})."}


def uninstall_driver() -> dict:
    script = f"""#!/bin/sh
set -e
lpadmin -x "{PRINTER_NAME}" 2>/dev/null || true
rm -f "{BACKEND_PATH}"
"""
    _run_admin(script)
    return {"ok": True, "message": f"{PRINTER_DISPLAY_NAME} printer and backend removed."}

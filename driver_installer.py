#!/usr/bin/env python3
"""Installs/uninstalls the POS 80C macOS CUPS driver (PPD, raster filter, custom backend)."""

import os
import subprocess
import tempfile

PRINTER_NAME = "POS 80C"
PPD_NAME = "POS80C-XP80.ppd"
BACKEND_NAME = "pos80c"

PPD_PATH = f"/Library/Printers/PPDs/Contents/Resources/{PPD_NAME}"
FILTER_PATH = "/usr/libexec/cups/filter/rastertosnailep-xprinter"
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


def get_status() -> dict:
    from printer_driver import list_cups_printers
    printers = list_cups_printers()
    uris = _cups_device_uris()
    return {
        "ok": True,
        "printer_name": PRINTER_NAME,
        "cups_printers": printers,
        "installed": PRINTER_NAME in printers,
        "device_uri": uris.get(PRINTER_NAME, ""),
        "ppd_installed": os.path.exists(PPD_PATH),
        "filter_installed": os.path.exists(FILTER_PATH),
        "backend_installed": os.path.exists(BACKEND_PATH),
    }


def _device_uri_for_config(config: dict) -> str:
    mode = config.get("connection_type", "usb")
    if mode == "network":
        ip = str(config.get("network_ip", "192.168.1.100")).strip()
        port = str(config.get("network_port", "9100")).strip()
        return f"{BACKEND_NAME}://{ip}:{port}"
    if mode == "usb":
        port = str(config.get("usb_port", "USBxx")).strip() or "USBxx"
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

    script = f"""#!/bin/sh
set -e
RES="{res}"
EXE="{exe}"
mkdir -p /Library/Printers/PPDs/Contents/Resources
mkdir -p /usr/libexec/cups/filter
mkdir -p /usr/libexec/cups/backend
cp "$RES/{PPD_NAME}" "{PPD_PATH}"
chmod 644 "{PPD_PATH}"
for arch in macx64 macarm64; do
  if [ -f "$RES/rastertosnailep-$arch" ]; then
    cp "$RES/rastertosnailep-$arch" "/usr/libexec/cups/filter/rastertosnailep-$arch"
    chmod 755 "/usr/libexec/cups/filter/rastertosnailep-$arch"
  fi
  if [ -f "$RES/rastertosnailep2-$arch" ]; then
    cp "$RES/rastertosnailep2-$arch" "/usr/libexec/cups/filter/rastertosnailep2-$arch"
    chmod 755 "/usr/libexec/cups/filter/rastertosnailep2-$arch"
  fi
done
ln -sf /usr/libexec/cups/filter/rastertosnailep-macx64 "{FILTER_PATH}"
cat > "{BACKEND_PATH}" <<'EOF'
#!/bin/sh
exec "{exe}" --cups-backend "$@"
EOF
chmod 755 "{BACKEND_PATH}"
lpadmin -x "{PRINTER_NAME}" 2>/dev/null || true
lpadmin -p "{PRINTER_NAME}" -E -v "{uri}" -P "{PPD_PATH}" \\
  -o PageSize=X72MMY210MM -L "POS 80C Thermal Receipt Printer"
cupsaccept "{PRINTER_NAME}"
cupsenable "{PRINTER_NAME}"
"""
    msg = _run_admin(script)
    return {"ok": True, "message": f"POS 80C driver installed ({uri}). {msg}"}


def uninstall_driver() -> dict:
    script = f"""#!/bin/sh
set -e
lpadmin -x "{PRINTER_NAME}" 2>/dev/null || true
rm -f "{BACKEND_PATH}"
"""
    msg = _run_admin(script)
    return {"ok": True, "message": f"POS 80C printer and backend removed. {msg}"}

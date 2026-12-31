import glob
import json
import os
import platform
import re
import subprocess
from typing import Optional

CONFIG_PATH = os.environ.get("POS80C_CONFIG_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "printer_config.json")

DEFAULT_CONFIG = {
    "connection_type": "usb",  # network | usb | serial | cups
    "network_ip": "192.168.1.100",
    "network_port": 9100,
    "usb_port": "USBxx",
    "usb_vendor_id": "",
    "usb_product_id": "",
    "usb_in_ep": "0x81",
    "usb_out_ep": "0x03",
    "usb_device_id": "",
    "serial_port": "/dev/tty.usbserial-0001",
    "serial_baudrate": 9600,
    "cups_printer_name": "",
    "paper_width_mm": 80,
    "chars_per_line": 48,
}


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = DEFAULT_CONFIG.copy()
            merged.update(data)
            return merged
        except Exception:
            return DEFAULT_CONFIG.copy()
    return DEFAULT_CONFIG.copy()


def save_config(config: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def _parse_int(value: str) -> int:
    value = str(value).strip()
    if value == "":
        raise ValueError("empty numeric value")
    if value.lower().startswith("0x"):
        return int(value, 16)
    return int(value)


def _normalize_hex_id(value: str) -> str:
    """Normalize USB IDs like '0x0416', '0416', '0x0416 (1046)' to '0x0416'."""
    if value is None:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    # system_profiler sometimes gives '0x0416' or '0x0416 (1046)' or decimal
    m = re.search(r"0x([0-9a-fA-F]+)", s)
    if m:
        return "0x" + m.group(1).lower()
    # maybe plain hex without 0x
    if re.fullmatch(r"[0-9a-fA-F]{4,}", s):
        return "0x" + s.lower()
    # decimal
    if re.fullmatch(r"\d+", s):
        return hex(int(s))
    return s


def _normalize_location_id(value: str) -> str:
    """Normalize macOS USB location IDs (e.g. '0x02200000', '0x02200000 / 2')."""
    if value is None:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    m = re.search(r"0x([0-9a-fA-F]+)", s)
    if m:
        return "0x" + m.group(1).lower()
    if re.fullmatch(r"[0-9a-fA-F]+", s):
        return "0x" + s.lower()
    if re.fullmatch(r"\d+", s):
        try:
            return hex(int(s))
        except Exception:
            return s
    return s


def _find_libusb_backend():
    """Find a working libusb1 backend, preferring bundled libusb-package then .app/Homebrew paths."""
    import sys

    try:
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
        if backend is not None:
            return backend
    except Exception:
        pass

    try:
        import usb.backend.libusb1
    except ImportError:
        return None

    candidates = []
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", "")
        if base:
            candidates.extend([
                os.path.join(base, "libusb_package", "libusb-1.0.dylib"),
                os.path.join(base, "libusb-1.0.dylib"),
                os.path.join(base, "lib", "libusb-1.0.dylib"),
            ])
        exe_dir = os.path.dirname(os.path.realpath(sys.executable))
        candidates.extend([
            os.path.join(exe_dir, "..", "Frameworks", "libusb-1.0.dylib"),
            os.path.join(exe_dir, "..", "Resources", "libusb_package", "libusb-1.0.dylib"),
            os.path.join(exe_dir, "..", "Resources", "libusb-1.0.dylib"),
        ])

    candidates.extend([
        "/opt/homebrew/opt/libusb/lib/libusb-1.0.dylib",
        "/opt/homebrew/lib/libusb-1.0.dylib",
        "/usr/local/opt/libusb/lib/libusb-1.0.dylib",
        "/usr/local/lib/libusb-1.0.dylib",
    ])

    for path in candidates:
        if path and os.path.exists(path):
            backend = usb.backend.libusb1.get_backend(find_library=lambda _, p=path: p)
            if backend is not None:
                return backend

    return usb.backend.libusb1.get_backend()


def _detect_usb_endpoints(dev, fallback_in: int, fallback_out: int) -> tuple:
    """Return valid (in_ep, out_ep) for the USB device, preferring configured endpoints if present."""
    try:
        import usb.util
        in_eps = []
        out_eps = []
        for cfg in dev:
            for intf in cfg:
                for ep in intf:
                    direction = usb.util.endpoint_direction(ep.bEndpointAddress)
                    if direction == usb.util.ENDPOINT_IN:
                        in_eps.append(ep.bEndpointAddress)
                    elif direction == usb.util.ENDPOINT_OUT:
                        out_eps.append(ep.bEndpointAddress)
        out_ep = fallback_out if fallback_out in out_eps else (out_eps[0] if out_eps else fallback_out)
        in_ep = fallback_in if fallback_in in in_eps else (in_eps[0] if in_eps else fallback_in)
        return in_ep, out_ep
    except Exception:
        return fallback_in, fallback_out


class PrinterDriver:
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self._printer = None

    def close(self):
        if self._printer is not None:
            try:
                self._printer.close()
            except Exception:
                pass
            self._printer = None

    def update_config(self, config: dict):
        self.close()
        self.config = config
        save_config(config)

    def _get_escpos_printer(self):
        if self._printer is not None:
            return self._printer

        ctype = self.config.get("connection_type", "network")
        try:
            from escpos.printer import Network, Usb, Serial
        except ImportError as e:
            raise RuntimeError(
                "python-escpos is not installed. Run: pip3 install -r requirements.txt"
            ) from e

        if ctype == "network":
            ip = self.config.get("network_ip", "192.168.1.100")
            port = int(self.config.get("network_port", 9100))
            self._printer = Network(ip, port=port, timeout=10)
        elif ctype == "usb":
            vendor_raw = self.config.get("usb_vendor_id", "")
            product_raw = self.config.get("usb_product_id", "")
            port = str(self.config.get("usb_port", "USBxx") or "USBxx").strip()
            device_id = str(self.config.get("usb_device_id", "") or "").strip()

            # Resolve by selected USB port/device_id in real time (offline, via system_profiler/pyusb list).
            if (not str(vendor_raw).strip() or not str(product_raw).strip() or port not in ("", "USBxx") or device_id):
                detected = list_usb_printer_ports()
                selected = None
                for d in detected:
                    if device_id and d.get("device_id") == device_id:
                        selected = d
                        break
                if selected is None and port and port != "USBxx":
                    for d in detected:
                        if d.get("port") == port:
                            selected = d
                            break
                # Fallback: match by VID/PID if provided
                if selected is None and str(vendor_raw).strip() and str(product_raw).strip():
                    nv = _normalize_hex_id(vendor_raw)
                    np = _normalize_hex_id(product_raw)
                    for d in detected:
                        if d.get("vendor_id") == nv and d.get("product_id") == np:
                            selected = d
                            break
                if selected and str(selected.get("port")) != "USBxx":
                    vendor_raw = vendor_raw or selected.get("vendor_id", "")
                    product_raw = product_raw or selected.get("product_id", "")
                    # Keep config aligned with actual selected device
                    self.config["usb_port"] = selected.get("port", port)
                    self.config["usb_device_id"] = selected.get("device_id", device_id)
                    if selected.get("vendor_id"):
                        self.config["usb_vendor_id"] = selected.get("vendor_id")
                    if selected.get("product_id"):
                        self.config["usb_product_id"] = selected.get("product_id")

            if not str(vendor_raw).strip() or not str(product_raw).strip():
                raise RuntimeError(
                    "No USB printer selected. Connect the printer, click Refresh, select USB1/USB2..., then Save."
                )
            vendor = _parse_int(str(vendor_raw))
            product = _parse_int(str(product_raw))
            in_ep = _parse_int(self.config.get("usb_in_ep", "0x81"))
            out_ep = _parse_int(self.config.get("usb_out_ep", "0x03"))

            backend = _find_libusb_backend()
            if backend is None:
                raise RuntimeError(
                    "Direct USB printing requires libusb, which was not found. "
                    "Reinstall the latest POS 80C app or install via Homebrew: brew install libusb "
                    "(or switch to CUPS mode using POS_80C)."
                )

            import usb.core
            dev = usb.core.find(idVendor=vendor, idProduct=product, backend=backend)
            if dev is None:
                raise RuntimeError(
                    f"USB printer ({hex(vendor)}:{hex(product)}) not found. Check the USB cable and selected port."
                )
            in_ep, out_ep = _detect_usb_endpoints(dev, in_ep, out_ep)

            printer = Usb(
                vendor,
                product,
                usb_args={"backend": backend},
                in_ep=in_ep,
                out_ep=out_ep,
                timeout=5000,
            )
            printer.open(raise_not_found=True)
            self._printer = printer
        elif ctype == "serial":
            port = self.config.get("serial_port", "/dev/tty.usbserial-0001")
            baudrate = int(self.config.get("serial_baudrate", 9600))
            self._printer = Serial(devfile=port, baudrate=baudrate, timeout=10)
        else:
            raise RuntimeError(f"Unsupported ESC/POS connection type: {ctype}")

        return self._printer

    def connect(self) -> str:
        ctype = self.config.get("connection_type", "network")
        if ctype == "cups":
            name = self.config.get("cups_printer_name", "").strip()
            if not name:
                printers = list_cups_printers()
                if printers:
                    return f"CUPS ready. Detected printers: {', '.join(printers)}"
                return "CUPS mode selected but no printer name set and no printers detected."
            return f"CUPS mode ready. Printer: {name}"

        try:
            self._get_escpos_printer()
            if ctype == "network":
                return f"Connected to network printer {self.config.get('network_ip')}:{self.config.get('network_port')}"
            if ctype == "usb":
                port = self.config.get("usb_port", "USBxx")
                return f"USB printer opened successfully ({port}, VID={self.config.get('usb_vendor_id')}, PID={self.config.get('usb_product_id')})."
            if ctype == "serial":
                return f"Serial printer opened on {self.config.get('serial_port')}."
            return "Connected."
        finally:
            if ctype == "usb":
                self.close()

    def _print_text_cups(self, text: str) -> str:
        printer_name = self.config.get("cups_printer_name", "").strip()
        if not printer_name:
            printers = list_cups_printers()
            if len(printers) == 1:
                printer_name = printers[0]
            elif len(printers) == 0:
                raise RuntimeError("No CUPS printer found. Add a printer in macOS System Settings > Printers & Scanners.")
            else:
                raise RuntimeError(f"Multiple CUPS printers found. Set printer name. Available: {', '.join(printers)}")

        proc = subprocess.run(
            ["lp", "-d", printer_name],
            input=text.encode("utf-8"),
            capture_output=True,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="ignore").strip()
            out = proc.stdout.decode("utf-8", errors="ignore").strip()
            raise RuntimeError(f"CUPS print failed: {err or out or 'unknown error'}")
        out = proc.stdout.decode("utf-8", errors="ignore").strip()
        return out or "Sent to CUPS printer."

    def print_text(self, text: str, cut: bool = True, open_drawer: bool = False) -> str:
        if not text.strip():
            raise RuntimeError("Text is empty.")

        ctype = self.config.get("connection_type", "network")
        if ctype == "cups":
            result = self._print_text_cups(text + "\n\n\n")
            return result

        p = self._get_escpos_printer()
        try:
            try:
                p.set(align="left", font="a", width=1, height=1)
            except Exception:
                pass

            lines = text.splitlines() or [text]
            for line in lines:
                p.text(line + "\n")

            if open_drawer:
                try:
                    p.cashdraw(2)
                except Exception:
                    try:
                        p._raw(b"\x1b\x70\x00\x19\xfa")
                    except Exception:
                        pass

            if cut:
                try:
                    p.cut()
                except Exception:
                    try:
                        p.text("\n\n\n\n")
                        p.cut()
                    except Exception:
                        pass
            return "Print job sent successfully."
        finally:
            if ctype == "usb":
                self.close()

    def print_test_page(self) -> str:
        width = int(self.config.get("chars_per_line", 48))
        line = "=" * min(width, 48)
        now = _now_str()
        usb_port = self.config.get("usb_port", "USBxx")
        ctype = self.config.get("connection_type")
        conn_label = ctype
        if ctype == "usb":
            conn_label = f"usb ({usb_port})"
        text = (
            f"{line}\n"
            "POS80C PRINTER TEST\n"
            f"{line}\n"
            f"Date: {now}\n"
            f"Connection: {conn_label}\n"
            f"Paper: {self.config.get('paper_width_mm')}mm\n"
            f"{line}\n"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ\n"
            "abcdefghijklmnopqrstuvwxyz\n"
            "0123456789\n"
            "!@#$%^&*()_+-=[]{};:,.<>/?\n"
            f"{line}\n"
            "Thai/Unicode sample:\n"
            "สวัสดี ทดสอบเครื่องพิมพ์\n"
            "Thank you / ขอบคุณ\n"
            f"{line}\n"
            "If you can read this,\n"
            "the printer is working.\n"
            f"{line}\n\n"
        )
        return self.print_text(text, cut=True, open_drawer=False)

    def cut_paper(self) -> str:
        ctype = self.config.get("connection_type", "network")
        if ctype == "cups":
            raise RuntimeError("Paper cut is not supported in CUPS mode. Use Network/USB/Serial ESC/POS mode.")
        p = self._get_escpos_printer()
        try:
            try:
                p.cut()
            except Exception:
                p.text("\n\n\n\n")
                p.cut()
            return "Cut command sent."
        finally:
            if ctype == "usb":
                self.close()

    def open_cash_drawer(self) -> str:
        ctype = self.config.get("connection_type", "network")
        if ctype == "cups":
            raise RuntimeError("Cash drawer is not supported in CUPS mode. Use Network/USB/Serial ESC/POS mode.")
        p = self._get_escpos_printer()
        try:
            try:
                p.cashdraw(2)
            except Exception:
                p._raw(b"\x1b\x70\x00\x19\xfa")
            return "Cash drawer command sent."
        finally:
            if ctype == "usb":
                self.close()

    def print_image(self, image_path: str, cut: bool = True) -> str:
        if not image_path or not os.path.exists(image_path):
            raise RuntimeError("Image file not found.")
        ctype = self.config.get("connection_type", "network")
        if ctype == "cups":
            printer_name = self.config.get("cups_printer_name", "").strip()
            if not printer_name:
                printers = list_cups_printers()
                if len(printers) == 1:
                    printer_name = printers[0]
                else:
                    raise RuntimeError("Set CUPS printer name to print images.")
            proc = subprocess.run(["lp", "-d", printer_name, image_path], capture_output=True)
            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", errors="ignore").strip()
                raise RuntimeError(f"CUPS image print failed: {err}")
            return "Image sent to CUPS printer."

        p = self._get_escpos_printer()
        try:
            try:
                p.image(image_path)
            except Exception as e:
                raise RuntimeError(f"Image print failed: {e}") from e
            if cut:
                try:
                    p.cut()
                except Exception:
                    pass
            return "Image print job sent."
        finally:
            if ctype == "usb":
                self.close()


def _now_str() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def list_cups_printers() -> list:
    if platform.system() not in ("Darwin", "Linux"):
        return []
    try:
        proc = subprocess.run(["lpstat", "-p"], capture_output=True, text=True, timeout=5)
        printers = []
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "printer":
                printers.append(parts[1])
        if printers:
            return printers
        proc2 = subprocess.run(["lpstat", "-a"], capture_output=True, text=True, timeout=5)
        for line in proc2.stdout.splitlines():
            parts = line.split()
            if parts:
                printers.append(parts[0])
        seen = set()
        out = []
        for p in printers:
            if p not in seen:
                seen.add(p)
                out.append(p)
        return out
    except Exception:
        return []


def list_serial_ports() -> list:
    ports = []
    patterns = ["/dev/tty.*", "/dev/cu.*"]
    for pat in patterns:
        for p in glob.glob(pat):
            if "usb" in p.lower() or "serial" in p.lower() or "wch" in p.lower() or "uart" in p.lower():
                ports.append(p)
    try:
        from serial.tools import list_ports
        for p in list_ports.comports():
            if p.device not in ports:
                ports.append(p.device)
    except Exception:
        pass
    seen = set()
    out = []
    for p in ports:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _walk_usb_items(items, out):
    for it in items:
        name = it.get("_name", "") or it.get("name", "")
        vid = it.get("vendor_id", "") or it.get("idVendor", "")
        pid = it.get("product_id", "") or it.get("idProduct", "")
        location_id = it.get("location_id", "")
        serial_num = it.get("serial_num", "")
        # Heuristic: include devices that look like printers/POS or have vendor/product ids and are not hubs/controllers only.
        # On macOS system_profiler, many entries have vendor_id/product_id; we include them but skip obvious root buses.
        if vid or pid:
            out.append(
                {
                    "name": name,
                    "vendor_id": _normalize_hex_id(vid),
                    "product_id": _normalize_hex_id(pid),
                    "location_id": _normalize_location_id(location_id),
                    "serial_num": str(serial_num),
                }
            )
        for key in ("_items", "items"):
            if key in it and isinstance(it[key], list):
                _walk_usb_items(it[key], out)


def _usb_device_id(d: dict) -> str:
    """Stable ID for a detected USB device so port selection survives list reordering."""
    loc = _normalize_location_id(d.get("location_id", ""))
    vid = _normalize_hex_id(d.get("vendor_id", ""))
    pid = _normalize_hex_id(d.get("product_id", ""))
    serial = str(d.get("serial_num") or "").strip().lower()
    if loc:
        return f"loc:{loc}"
    if serial:
        return f"ser:{serial}|{vid}|{pid}"
    name = str(d.get("name") or "").strip().lower()
    return f"dev:{vid}|{pid}|{name}"


def _is_probable_printer_device(d: dict) -> bool:
    name = str(d.get("name") or "").lower()
    keywords = [
        "print", "pos", "receipt", "thermal", "escpos", "esc/pos",
        "xprinter", "zijiang", "sprt", "bixolon", "epson", "star", "rongta",
    ]
    return any(kw in name for kw in keywords)


def list_usb_printer_ports() -> list:
    """
    Return USB ports as USB1, USB2, ... for each detected USB device.
    If no USB device is detected, returns a single USBxx placeholder.
    """
    devices = []

    # macOS: system_profiler (works offline, no libusb dependency)
    if platform.system() == "Darwin":
        try:
            proc = subprocess.run(
                ["system_profiler", "SPUSBDataType", "-json"],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                raw = []
                _walk_usb_items(data.get("SPUSBDataType", []), raw)
                # Filter out entries without both ids (some hubs/controllers may lack product id)
                for d in raw:
                    if d.get("vendor_id") and d.get("product_id"):
                        devices.append(d)
        except Exception:
            pass

    # Fallback: pyusb (works when libusb installed)
    if not devices:
        try:
            import usb.core  # type: ignore
            import usb.util  # type: ignore

            for dev in usb.core.find(find_all=True):
                try:
                    name = usb.util.get_string(dev, dev.iProduct) or "USB Device"
                except Exception:
                    name = "USB Device"
                try:
                    serial_num = usb.util.get_string(dev, dev.iSerialNumber) or ""
                except Exception:
                    serial_num = ""
                try:
                    location_id = hex(int(getattr(dev, "bus", 0)) << 24 | int(getattr(dev, "address", 0)))
                except Exception:
                    location_id = ""
                devices.append(
                    {
                        "name": name,
                        "vendor_id": hex(int(dev.idVendor)),
                        "product_id": hex(int(dev.idProduct)),
                        "location_id": location_id,
                        "serial_num": str(serial_num),
                    }
                )
        except Exception:
            pass

    # De-duplicate by stable device id
    seen = set()
    uniq = []
    for d in devices:
        d["location_id"] = _normalize_location_id(d.get("location_id", ""))
        d["vendor_id"] = _normalize_hex_id(d.get("vendor_id", ""))
        d["product_id"] = _normalize_hex_id(d.get("product_id", ""))
        d["device_id"] = _usb_device_id(d)
        key = d["device_id"]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(d)

    # Prioritize likely printer/POS devices by name but keep all detected devices.
    def score(d):
        name = (d.get("name") or "").lower()
        s = 0 if _is_probable_printer_device(d) else 10
        return (s, name, d.get("vendor_id", ""), d.get("product_id", ""), d.get("location_id", ""))

    uniq.sort(key=score)

    ports = []
    for i, d in enumerate(uniq, start=1):
        d2 = dict(d)
        d2["port"] = f"USB{i}"
        d2["kind"] = "printer" if _is_probable_printer_device(d) else "usb"
        ports.append(d2)

    if not ports:
        ports = [
            {
                "port": "USBxx",
                "name": "No USB device detected (connect printer USB cable and refresh)",
                "vendor_id": "",
                "product_id": "",
                "location_id": "",
                "serial_num": "",
                "device_id": "",
                "kind": "none",
            }
        ]
    return ports

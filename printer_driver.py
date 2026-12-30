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
    "serial_port": "/dev/tty.usbserial-0001",
    "serial_baudrate": 9600,
    "cups_printer_name": "",
    "paper_width_mm": 80,
    "chars_per_line": 48,
    "update_repo": "TSD-Solution/POS-80C",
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


class PrinterDriver:
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self._printer = None

    def update_config(self, config: dict):
        self.config = config
        save_config(config)
        self._printer = None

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
            if not str(vendor_raw).strip() or not str(product_raw).strip():
                raise RuntimeError(
                    "USB VID/PID not set. Select a detected USB port (USB1/USB2...) or enter VID/PID manually."
                )
            vendor = _parse_int(str(vendor_raw))
            product = _parse_int(str(product_raw))
            in_ep = _parse_int(self.config.get("usb_in_ep", "0x81"))
            out_ep = _parse_int(self.config.get("usb_out_ep", "0x03"))
            self._printer = Usb(vendor, product, in_ep=in_ep, out_ep=out_ep, timeout=0)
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

        p = self._get_escpos_printer()
        if ctype == "network":
            return f"Connected to network printer {self.config.get('network_ip')}:{self.config.get('network_port')}"
        if ctype == "usb":
            port = self.config.get("usb_port", "USBxx")
            return f"USB printer opened successfully ({port}, VID={self.config.get('usb_vendor_id')}, PID={self.config.get('usb_product_id')})."
        if ctype == "serial":
            return f"Serial printer opened on {self.config.get('serial_port')}."
        return "Connected."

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
            p.cut()
        except Exception:
            p.text("\n\n\n\n")
            p.cut()
        return "Cut command sent."

    def open_cash_drawer(self) -> str:
        ctype = self.config.get("connection_type", "network")
        if ctype == "cups":
            raise RuntimeError("Cash drawer is not supported in CUPS mode. Use Network/USB/Serial ESC/POS mode.")
        p = self._get_escpos_printer()
        try:
            p.cashdraw(2)
        except Exception:
            p._raw(b"\x1b\x70\x00\x19\xfa")
        return "Cash drawer command sent."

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
            p.image(image_path)
        except Exception as e:
            raise RuntimeError(f"Image print failed: {e}") from e
        if cut:
            try:
                p.cut()
            except Exception:
                pass
        return "Image print job sent."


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
                    "location_id": str(location_id),
                    "serial_num": str(serial_num),
                }
            )
        for key in ("_items", "items"):
            if key in it and isinstance(it[key], list):
                _walk_usb_items(it[key], out)


def list_usb_printer_ports() -> list:
    """
    Return USB ports in Windows-driver style: USB1, USB2, ...
    If no USB device is detected, returns a placeholder USBxx entry.
    """
    devices = []

    # macOS: system_profiler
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

            for dev in usb.core.find(find_all=True):
                try:
                    name = usb.util.get_string(dev, dev.iProduct) or "USB Device"
                except Exception:
                    name = "USB Device"
                devices.append(
                    {
                        "name": name,
                        "vendor_id": hex(int(dev.idVendor)),
                        "product_id": hex(int(dev.idProduct)),
                        "location_id": "",
                        "serial_num": "",
                    }
                )
        except Exception:
            pass

    # De-duplicate by vid/pid/location/name
    seen = set()
    uniq = []
    for d in devices:
        key = (d.get("vendor_id"), d.get("product_id"), d.get("location_id"), d.get("name"))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(d)

    # Prioritize likely printer/POS devices by name
    def score(d):
        name = (d.get("name") or "").lower()
        s = 0
        for kw in ["print", "pos", "receipt", "thermal", "epson", "xprinter", "zijiang", "sprt", "bixolon"]:
            if kw in name:
                s -= 10
        return (s, name)

    uniq.sort(key=score)

    ports = []
    for i, d in enumerate(uniq, start=1):
        d2 = dict(d)
        d2["port"] = f"USB{i}"
        ports.append(d2)

    if not ports:
        ports = [
            {
                "port": "USBxx",
                "name": "No USB printer detected (connect POS80C USB cable and refresh)",
                "vendor_id": "",
                "product_id": "",
                "location_id": "",
                "serial_num": "",
            }
        ]
    return ports

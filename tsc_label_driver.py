#!/usr/bin/env python3
"""Native TSC/TSPL label printing for TTP-244 and compatible TSC printers."""

import os
import socket
import subprocess
import tempfile


def _int(value, default=0):
    try:
        return int(str(value).strip(), 0)
    except Exception:
        return default


def _safe_text(value):
    return str(value or "").replace("\r", " ").replace("\n", " ").replace('"', "'")


def _bitmap_bytes(image, threshold=128):
    from PIL import Image

    image = image.convert("L")
    width, height = image.size
    row_bytes = (width + 7) // 8
    data = bytearray()
    pixels = image.load()
    for y in range(height):
        for bx in range(row_bytes):
            byte = 0
            for bit in range(8):
                x = bx * 8 + bit
                if x < width and pixels[x, y] < threshold:
                    byte |= 1 << (7 - bit)
            data.append(byte)
    return width, height, row_bytes, bytes(data)


def build_tspl(config: dict, objects: list) -> bytes:
    width = max(10, _int(config.get("label_width_mm"), 50))
    height = max(10, _int(config.get("label_height_mm"), 30))
    gap = max(0, _int(config.get("label_gap_mm"), 3))
    dpi = _int(config.get("label_dpi"), 203)
    lines = [
        f"SIZE {width} mm,{height} mm",
        f"GAP {gap} mm,0 mm",
        "DIRECTION 1",
        "REFERENCE 0,0",
        "SET PEEL OFF",
        "SET CUTTER OFF",
        "CLS",
    ]
    output = bytearray(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    for obj in objects or []:
        kind = str(obj.get("type") or "").lower()
        x = max(0, _int(obj.get("x"), 0))
        y = max(0, _int(obj.get("y"), 0))
        if kind == "text":
            font = _safe_text(obj.get("font") or "0")
            sx = max(1, _int(obj.get("scale_x"), 1))
            sy = max(1, _int(obj.get("scale_y"), 1))
            text = _safe_text(obj.get("text"))
            output.extend(f'TEXT {x},{y},"{font}",0,{sx},{sy},"{text}"\r\n'.encode("utf-8"))
        elif kind == "barcode":
            height_px = max(10, _int(obj.get("height"), 80))
            narrow = max(1, _int(obj.get("narrow"), 2))
            wide = max(narrow, _int(obj.get("wide"), 4))
            data = _safe_text(obj.get("data"))
            human = 1 if bool(obj.get("human_readable", True)) else 0
            output.extend(
                f'BARCODE {x},{y},"128",{height_px},{human},0,{narrow},{wide},"{data}"\r\n'.encode("utf-8")
            )
        elif kind == "qr":
            cell = max(1, _int(obj.get("cell"), 6))
            data = _safe_text(obj.get("data"))
            output.extend(f'QRCODE {x},{y},L,{cell},A,0,M2,S7,"{data}"\r\n'.encode("utf-8"))
        elif kind == "image":
            path = str(obj.get("path") or "")
            if not path or not os.path.exists(path):
                raise RuntimeError("Label image file not found.")
            from PIL import Image

            image = Image.open(path)
            target_width = max(8, _int(obj.get("width"), 200))
            target_height = max(8, _int(obj.get("height"), 200))
            image.thumbnail((target_width, target_height), Image.Resampling.LANCZOS)
            width_px, height_px, row_bytes, bitmap = _bitmap_bytes(image)
            output.extend(f"BITMAP {x},{y},{row_bytes},{height_px},0,".encode("ascii"))
            output.extend(bitmap)
            output.extend(b"\r\n")
        else:
            raise RuntimeError(f"Unsupported label object: {kind or 'empty'}")
    output.extend(b"PRINT 1,1\r\n")
    return bytes(output)


def _usb_write(config: dict, data: bytes):
    from printer_driver import _find_libusb_backend, _parse_int
    import usb.core

    vendor = _parse_int(config.get("usb_vendor_id", ""))
    product = _parse_int(config.get("usb_product_id", ""))
    if not vendor or not product:
        raise RuntimeError("Select a TSC TTP-244 USB device and save its VID/PID.")
    backend = _find_libusb_backend()
    if backend is None:
        raise RuntimeError("libusb is unavailable. Install libusb or use Network/CUPS.")
    dev = usb.core.find(idVendor=vendor, idProduct=product, backend=backend)
    if dev is None:
        raise RuntimeError(f"TSC USB printer ({hex(vendor)}:{hex(product)}) not found.")
    try:
        dev.set_configuration()
        cfg = dev.get_active_configuration()
        interface = cfg[(0, 0)]
        endpoint = None
        for ep in interface:
            if (ep.bEndpointAddress & 0x80) == 0:
                endpoint = ep
                break
        if endpoint is None:
            raise RuntimeError("No USB OUT endpoint found for TSC printer.")
        endpoint.write(data)
    finally:
        try:
            usb.util.dispose_resources(dev)
        except Exception:
            pass


def _network_write(config: dict, data: bytes):
    ip = str(config.get("network_ip") or "").strip()
    port = _int(config.get("network_port"), 9100)
    if not ip:
        raise RuntimeError("Set the TSC printer IP address.")
    with socket.create_connection((ip, port), timeout=10) as sock:
        sock.settimeout(10)
        sock.sendall(data)


def _cups_write(config: dict, data: bytes):
    queue = str(config.get("cups_printer_name") or "").strip()
    if not queue:
        raise RuntimeError("Set a macOS CUPS raw queue for the TSC printer.")
    fd, path = tempfile.mkstemp(prefix="tsc_label_", suffix=".prn")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        proc = subprocess.run(["lp", "-d", queue, "-o", "raw", path], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "CUPS label print failed.")
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def print_label(config: dict, objects: list) -> str:
    data = build_tspl(config, objects)
    mode = str(config.get("connection_type") or "usb").lower()
    if mode == "usb":
        _usb_write(config, data)
    elif mode == "network":
        _network_write(config, data)
    elif mode == "cups":
        _cups_write(config, data)
    else:
        raise RuntimeError(f"Unsupported TSC connection type: {mode}")
    return f"Label sent to TTP-244 ({mode})."

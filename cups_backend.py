#!/usr/bin/env python3
"""CUPS backend for POS 80C: exposes pos80c://USB1, pos80c://USB2 ... and pos80c://IP:9100."""

import os
import socket
import sys
import urllib.parse
import usb.core
import usb.util

from printer_driver import (
    _detect_usb_endpoints,
    _find_libusb_backend,
    _parse_int,
    list_usb_printer_ports,
)

BACKEND_NAME = "pos80c"


def _discover():
    ports = list_usb_printer_ports()
    for d in ports:
        port = d.get("port", "USBxx")
        if port == "USBxx":
            continue
        name = (d.get("name") or "POS 80C").replace('"', "'")
        vid = (d.get("vendor_id") or "").strip()
        pid = (d.get("product_id") or "").strip()
        query = ""
        if vid and pid:
            query = "?" + urllib.parse.urlencode({"vid": vid, "pid": pid})
        uri = f"{BACKEND_NAME}://{port}{query}"
        print(f'direct {uri} "POS 80C" "{name} ({port})" "{port}" ""', flush=True)


def _resolve_usb_ids(port: str, query: dict):
    """Resolve (vendor_id, product_id) from query params or detected USB port list."""
    vid_q = (query.get("vid") or [""])[0].strip()
    pid_q = (query.get("pid") or [""])[0].strip()
    if vid_q and pid_q:
        return _parse_int(vid_q), _parse_int(pid_q)

    ports = list_usb_printer_ports()
    for d in ports:
        if d.get("port") == port and d.get("vendor_id") and d.get("product_id"):
            return _parse_int(d["vendor_id"]), _parse_int(d["product_id"])
    raise RuntimeError(f"No USB printer found for {port}")


def _send_usb(port: str, query: dict, data: bytes):
    if not data:
        return

    vid, pid = _resolve_usb_ids(port, query)
    backend = _find_libusb_backend()
    if backend is None:
        raise RuntimeError("libusb backend not available inside POS 80C.")

    dev = usb.core.find(idVendor=vid, idProduct=pid, backend=backend)
    if dev is None:
        raise RuntimeError(f"USB printer {port} ({hex(vid)}:{hex(pid)}) is not connected.")

    try:
        try:
            if dev.is_kernel_driver_active(0):
                dev.detach_kernel_driver(0)
        except Exception:
            pass

        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass

        _, out_ep_addr = _detect_usb_endpoints(dev, 0x81, 0x01)
        cfg = dev.get_active_configuration()
        out_ep = None
        for intf in cfg:
            for ep in intf:
                if ep.bEndpointAddress == out_ep_addr:
                    out_ep = ep
                    break
            if out_ep is not None:
                break
        if out_ep is None:
            for intf in cfg:
                for ep in intf:
                    if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                        out_ep = ep
                        break
                if out_ep is not None:
                    break
        if out_ep is None:
            raise RuntimeError(f"No bulk OUT endpoint found for {port} ({hex(vid)}:{hex(pid)}).")

        chunk = 4096
        for i in range(0, len(data), chunk):
            out_ep.write(data[i:i + chunk], timeout=10000)
    finally:
        try:
            usb.util.dispose_resources(dev)
        except Exception:
            pass


def _send_network(host: str, port: int, data: bytes):
    if not data:
        return
    with socket.create_connection((host, port), timeout=15) as sock:
        sock.sendall(data)


def _read_job_data(job_file):
    if job_file and job_file != "-":
        if not os.path.exists(job_file):
            raise RuntimeError(f"Job file missing: {job_file}")
        with open(job_file, "rb") as f:
            return f.read()
    return sys.stdin.buffer.read()


def _parse_job_args(args):
    """
    Support CUPS backend invocation forms:
    - 5 args: job-id user title copies options          (data from stdin, URI from DEVICE_URI env)
    - 6 args: job-id user title copies options file     (data from file,  URI from DEVICE_URI env)
    - 7 args: device-uri job-id user title copies options file  (legacy direct invocation)
    """
    if len(args) >= 7:
        uri = args[0]
        job_file = args[6]
    elif len(args) == 6:
        uri = os.environ.get("DEVICE_URI", "").strip()
        job_file = args[5]
    elif len(args) == 5:
        uri = os.environ.get("DEVICE_URI", "").strip()
        job_file = None
    else:
        raise RuntimeError(
            f"Invalid backend argument count ({len(args)}). "
            f"Expected 5/6 CUPS args with DEVICE_URI env."
        )
    if not uri:
        raise RuntimeError("DEVICE_URI environment variable is missing.")
    return uri, job_file


def _print_job(args):
    uri, job_file = _parse_job_args(args)
    data = _read_job_data(job_file)

    parsed = urllib.parse.urlparse(uri)
    if parsed.scheme != BACKEND_NAME:
        raise RuntimeError(f"Unsupported URI: {uri}")

    target = parsed.netloc or parsed.path.lstrip("/")
    query = urllib.parse.parse_qs(parsed.query)

    if target.startswith("USB"):
        _send_usb(target, query, data)
    elif ":" in target:
        host, port = target.rsplit(":", 1)
        _send_network(host, int(port), data)
    else:
        raise RuntimeError(f"Unknown target in URI: {uri}")


def main():
    args = [a for a in sys.argv[1:] if a != "--cups-backend"]
    if len(args) == 0:
        _discover()
        return
    try:
        _print_job(args)
    except Exception as e:
        msg = str(e) or type(e).__name__
        print(f"ERROR: {BACKEND_NAME}: {msg}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

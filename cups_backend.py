#!/usr/bin/env python3
"""CUPS backend for POS 80C: exposes pos80c://USB1, pos80c://USB2 ... and pos80c://IP:9100."""

import os
import socket
import sys
import usb.core
import usb.util

from printer_driver import list_usb_printer_ports, _parse_int

BACKEND_NAME = "pos80c"


def _discover():
    ports = list_usb_printer_ports()
    for d in ports:
        port = d.get("port", "USBxx")
        if port == "USBxx":
            continue
        name = (d.get("name") or "POS 80C").replace('"', "'")
        uri = f"{BACKEND_NAME}://{port}"
        line = f'direct {uri} "POS 80C" "{name} ({port})" "{port}" ""'
        print(line, flush=True)


def _send_usb(port, data):
    ports = list_usb_printer_ports()
    target = None
    for d in ports:
        if d.get("port") == port:
            target = d
            break
    if not target or not target.get("vendor_id") or not target.get("product_id"):
        raise RuntimeError(f"No USB printer found for {port}")

    vid = _parse_int(target["vendor_id"])
    pid = _parse_int(target["product_id"])
    dev = usb.core.find(idVendor=vid, idProduct=pid)
    if dev is None:
        raise RuntimeError(f"USB printer {port} ({hex(vid)}:{hex(pid)}) not found")

    try:
        if dev.is_kernel_driver_active(0):
            dev.detach_kernel_driver(0)
    except Exception:
        pass

    dev.set_configuration()
    cfg = dev.get_active_configuration()
    intf = cfg[(0, 0)]

    out_ep = None
    for ep in intf:
        if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
            out_ep = ep
            break
    if out_ep is None:
        raise RuntimeError(f"No bulk OUT endpoint found for {port}")

    chunk = out_ep.wMaxPacketSize or 64
    for i in range(0, len(data), chunk):
        out_ep.write(data[i:i + chunk])
    usb.util.dispose_resources(dev)


def _send_network(host, port, data):
    with socket.create_connection((host, port), timeout=15) as sock:
        sock.sendall(data)


def _print_job(argv):
    uri = argv[0]
    job_file = argv[6] if len(argv) > 6 else None
    if not job_file or not os.path.exists(job_file):
        raise RuntimeError("Job file missing")
    with open(job_file, "rb") as f:
        data = f.read()

    if not uri.startswith(BACKEND_NAME + "://"):
        raise RuntimeError(f"Unsupported URI: {uri}")
    target = uri[len(BACKEND_NAME) + 3:]

    if target.startswith("USB"):
        _send_usb(target, data)
    elif ":" in target:
        host, port = target.rsplit(":", 1)
        _send_network(host, int(port), data)
    else:
        raise RuntimeError(f"Unknown target: {target}")


def main():
    args = [a for a in sys.argv[1:] if a != "--cups-backend"]
    if len(args) == 0:
        _discover()
        return
    if len(args) < 7:
        print(f"usage: {BACKEND_NAME} device-uri job-id user title copies options file", file=sys.stderr)
        sys.exit(1)
    try:
        _print_job(args)
    except Exception as e:
        print(f"{BACKEND_NAME}: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

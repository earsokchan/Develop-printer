# POS 80C (macOS)

A native macOS desktop utility (PyWebView / WKWebView) for configuring, installing the CUPS driver for, and printing to **POS-80C** thermal receipt printers — built as the macOS counterpart to the original Windows `POS Printer Driver V8.03.exe`.

**Current Version:** `v1.0.9` · **Author:** [@earsokchan](https://www.earsokchan.dev) · **Supports:** macOS Intel (`x86_64`) & Apple Silicon (`arm64`)

---

## Features

- **Clean macOS Utility UI** — modern sidebar navigation, top connection-status pill, inline SVG icons, live thermal paper preview, and a collapsible activity log dock.
- **USB-First Connection Setup** — USB is selected by default (matching the original driver). Ports appear as `USB1`, `USB2`, … when printers are detected, or `USBxx` when none is connected, with automatic VID/PID detection.
- **Multiple Connection Modes**
  - **USB (Default)** — direct ESC/POS printing via `libusb` (auto-fills Vendor ID & Product ID).
  - **Network (TCP/IP)** — LAN / Wi-Fi printers on raw port `9100`.
  - **Serial (RS-232)** — RS-232 and USB-to-Serial adapters with configurable baudrate (`9600`–`115200`).
  - **CUPS** — print through an existing queue in **System Settings → Printers & Scanners**.
- **Built-in macOS Driver Installer** — installs the Xprinter PPD, ESC/POS raster filters (`x86_64` & `arm64`), and a custom `pos80c://` CUPS backend, registering **POS 80C** so any macOS app can print to it.
- **Print & Test Workspace** — one-click Test Page, Cut Paper, Cash Drawer kick pulse, Image printing (`PNG`, `JPG`, `BMP`, `GIF`), custom receipt text editor, toggle switches for cut/drawer actions, and a live `80 mm` / `58 mm` serrated thermal receipt preview.
- **TSC TTP-244 Label Designer** — native macOS TSPL label editor with text, Code 128 barcode, QR, and image objects; drag-positioned preview; USB, Network TCP/IP, and CUPS raw-queue printing. The existing POS-80C receipt workflow remains unchanged.
- **TSC Label Setup** — native macOS CUPS raw-queue installer for TTP-244 USB/Network, with an Open Printers & Scanners action. The Windows `tsc_driver.exe` is not run on macOS.
- **Architecture-Safe Auto Updates** — checks GitHub Releases automatically, downloads the DMG matching your Mac's CPU architecture (`arm64` or `x86_64`), verifies the binary with `lipo -archs` before replacing the app, and relaunches cleanly.

---

## Download & Install

1. Download the matching disk image from [GitHub Releases](https://github.com/earsokchan/Develop-printer/releases) (or use `POS 80C.dmg` in this repo):
   - **Apple Silicon (M1/M2/M3/M4):** `POS-80C-arm64.dmg`
   - **Intel Mac (`x86_64`):** `POS-80C-x86_64.dmg`
2. Double-click the `.dmg` and drag **POS 80C.app** into **Applications**.
3. Open **POS 80C** from Applications or Launchpad.

> Configuration is stored at:
> `~/Library/Application Support/POS80C Printer Tool/printer_config.json`

---

## Install the macOS Printer Driver

Open **POS 80C** → **Driver Installer** → **Install Driver**. macOS will prompt for your administrator password to install:

- **PPD Driver:** `/Library/Printers/PPDs/Contents/Resources/POS80C-XP80.ppd`
- **Raster Filter:** `/usr/libexec/cups/filter/rastertosnailep-xprinter` (bundled for both `arm64` and `x86_64`)
- **Custom CUPS Backend:** `/usr/libexec/cups/backend/pos80c` (`pos80c://USB1`, `pos80c://USB2`, or `pos80c://<IP>:9100`)
- **System Queue:** **POS 80C** (80 mm, 203 dpi), visible in **System Settings → Printers & Scanners**

Use **Uninstall** in the same view to remove the queue and backend.

---

## Notes & Troubleshooting

- **Direct USB ESC/POS** requires `libusb`:
  ```bash
  brew install libusb
  ```
- **Cut Paper** and **Open Cash Drawer** commands work in ESC/POS modes (USB / Network / Serial); CUPS queues may not pass raw ESC/POS commands.
- If a USB printer fails to print, verify its **Vendor ID**, **Product ID**, **Out EP**, and **In EP** in **Printer Setup**.
- **"Not supported on this Mac"** error: make sure you installed the DMG matching your Mac's architecture (`x86_64` for Intel, `arm64` for Apple Silicon). Starting in `v1.0.6`, the updater validates architecture automatically before replacing the app.

---

## Run & Build from Source

### Run locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python pos80_printer_app.py
```

### Build `.app` and `.dmg`

```bash
.venv/bin/pyinstaller --noconfirm --clean "POS 80C.spec"

STAGE=$(mktemp -d)
cp -R "dist/POS 80C.app" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "POS 80C" -srcfolder "$STAGE" -ov -format UDZO "POS 80C.dmg"
rm -rf "$STAGE"
```

---

## Automated Releases & Updates

The GitHub Actions workflow (`.github/workflows/release.yml`) automatically builds and publishes **both** architectures on push to `main` (or `v*` tag):

- `macos-latest` → `POS-80C-arm64.dmg`
- `macos-15-intel` → `POS-80C-x86_64.dmg`

To publish a new version:
1. Bump `CURRENT_VERSION` in `updater.py` and the version keys in `POS 80C.spec`.
2. Push to `main` (or create a `v<version>` tag).
3. GitHub Actions builds both DMGs and attaches them to the release.

The default update repository is `earsokchan/Develop-printer`. You can change it inside **Updates → Update Source** or via the `POS80C_UPDATE_REPO` environment variable.

---

## Project Structure

```text
.
├── pos80_printer_app.py          # Native macOS host (pywebview) & JS bridge API
├── printer_driver.py             # ESC/POS & CUPS printing + USB/Serial/CUPS discovery
├── tsc_label_driver.py           # Native TSC/TSPL TTP-244 label generation and output
├── driver_installer.py           # Installs/uninstalls CUPS PPD, filter, backend & queue
├── cups_backend.py               # Custom pos80c:// CUPS backend entrypoint
├── updater.py                    # Arch-aware GitHub Releases check & safe self-updater
├── POS 80C.spec                  # PyInstaller bundle spec (version & Info.plist)
├── requirements.txt              # Python dependencies
├── web/
│   ├── index.html                # App layout (Setup, Driver, Print & Test, Label Designer, Updates)
│   ├── style.css                 # UI styling & live thermal paper preview
│   ├── app.js                    # Frontend state, API calls, preview & update modal
│   └── logo.png                  # UI brand icon
├── assets/
│   ├── POS 80C.icns              # macOS app icon
│   ├── POS80C.iconset/           # Source icon sizes
│   ├── logo.png                  # App logo asset
│   └── driver/                   # PPD & raster filter binaries (arm64 & x86_64)
├── .github/workflows/release.yml # Dual-arch macOS CI build & GitHub Release workflow
├── POS 80C.dmg                   # Packaged macOS disk image
└── POS Printer Driver V8.03.exe  # Original Windows driver (reference)
```

---

## Copyright

Copyright © 2026 **@earsokchan** · [www.earsokchan.dev](https://www.earsokchan.dev)

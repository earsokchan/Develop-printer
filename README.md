# POS 80C (macOS)

A native macOS `.app` with a clean, website-style UI (HTML/CSS/JS inside a WKWebView window) for configuring and printing to a **POS-80C** thermal receipt printer.

**USB is the default connection mode.** The USB port dropdown shows `USB1`, `USB2`, ... when devices are detected, or `USBxx` when no USB printer is connected (matching the original POS printer driver).

## Files

- `POS 80C.dmg` – drag-to-install macOS disk image (no code needed)
- `dist/POS 80C.app` – built native macOS app (self-contained)
- `pos80_printer_app.py` – native app host (pywebview) + Python JS API
- `printer_driver.py` – ESC/POS + CUPS printing logic
- `web/index.html`, `web/style.css`, `web/app.js` – CSS-styled UI
- `requirements.txt` – Python dependencies
- `assets/logo.png`, `web/logo.png`, `assets/POS 80C.icns` – logo & app icon
- `POS Printer Driver V8.03.exe` – original Windows driver (reference)

Config is saved to `~/Library/Application Support/POS 80C/printer_config.json`.

## Install from DMG (no code needed)

Double-click **`POS 80C.dmg`**, then drag **POS 80C.app** into **Applications**. Open it from Launchpad or Applications — no Terminal or commands required.

## Run the app

Double-click **POS 80C.app** on your Desktop or in `/Applications` (installed for one-click use), or from Terminal:

```bash
open "/Users/macbook/Documents/TSD-solution/Develop printer/dist/POS 80C.app"
```

## Build from source

```bash
cd "/Users/macbook/Documents/TSD-solution/Develop printer"
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/pyinstaller --noconfirm --clean --windowed \
  --name "POS 80C" \
  --add-data "web:web" \
  --hidden-import=escpos.printer --hidden-import=usb.backend.libusb1 \
  --icon "assets/POS 80C.icns" \
  --osx-bundle-identifier=com.tsdsolution.pos80c \
  pos80_printer_app.py
```

Run without packaging:

```bash
.venv/bin/python pos80_printer_app.py
```

## Connection modes

- **USB (default)** – lists `USB1`, `USB2`, ... or `USBxx`. Auto-fills VID/PID when a device is detected. Direct USB ESC/POS needs `brew install libusb`.
- **Network (TCP/IP)** – POS80C LAN/Wi-Fi on port 9100.
- **Serial** – RS232 / USB-to-Serial.
- **CUPS** – uses a printer installed in System Settings → Printers & Scanners (e.g. `EML_POS_80C`).

## Notes

- `Cut Paper` and `Open Cash Drawer` work in ESC/POS modes (USB/Network/Serial); CUPS may not support raw ESC/POS commands.
- If USB printing fails, confirm the printer's VID/PID and endpoints, and install `libusb`.

## Install Driver (like the Windows EXE)

Open **POS 80C** → **Install Driver** tab → **Install Driver**.
This runs the macOS equivalent of `POS Printer Driver V8.03.exe`:

- Installs the Xprinter `POS80C-XP80.ppd` into `/Library/Printers/PPDs/Contents/Resources/`
- Installs the ESC/POS raster filters (`rastertosnailep-macx64`, `rastertosnailep-macarm64`) into `/usr/libexec/cups/filter/`
- Installs a custom CUPS backend `/usr/libexec/cups/backend/pos80c` exposing `pos80c://USB1`, `pos80c://USB2`, ... or `pos80c://<IP>:9100`
- Creates and enables the system printer queue **POS 80C** (80mm, 203dpi), visible in System Settings → Printers & Scanners and usable by any macOS app

macOS will prompt for your administrator password (native dialog). Use **Uninstall** to remove the queue and backend.

## Auto Updates (GitHub Releases)

POS 80C checks for updates on launch and shows a popup when a newer version is published. Click **Update Now** to download the latest `POS 80C.dmg` from GitHub Releases and replace the app automatically.

To publish a new version:
1. Bump `CURRENT_VERSION` in `updater.py`.
2. Rebuild `POS 80C.dmg` (see Build from source + DMG steps).
3. Create a GitHub Release tagged `v<version>` and attach `POS 80C.dmg`.

The default repository is `earsokchan/Develop-printer` (change it in **Updates → GitHub Repository** inside the app, or set `POS80C_UPDATE_REPO`).

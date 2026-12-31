# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_data_files

_libusb_binaries = []
_extra_datas = []
try:
    import libusb_package
    _libusb_path = libusb_package.get_library_path()
    if _libusb_path and os.path.exists(_libusb_path):
        _libusb_binaries.append((os.path.realpath(_libusb_path), 'libusb_package'))
        _libusb_binaries.append((os.path.realpath(_libusb_path), '.'))
    _extra_datas.extend(collect_data_files('libusb_package'))
except Exception:
    pass

if not _libusb_binaries:
    for _p in (
        '/opt/homebrew/opt/libusb/lib/libusb-1.0.dylib',
        '/opt/homebrew/lib/libusb-1.0.dylib',
        '/usr/local/opt/libusb/lib/libusb-1.0.dylib',
        '/usr/local/lib/libusb-1.0.dylib',
    ):
        if os.path.exists(_p):
            _libusb_binaries.append((os.path.realpath(_p), '.'))
            break

a = Analysis(
    ['pos80_printer_app.py'],
    pathex=[],
    binaries=_libusb_binaries,
    datas=[('web', 'web'), ('assets/driver', 'assets/driver'), *collect_data_files('escpos'), *collect_data_files('certifi'), *_extra_datas],
    hiddenimports=['escpos.printer', 'usb.backend.libusb1', 'libusb_package', 'certifi'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='POS 80C',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/POS 80C.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='POS 80C',
)
app = BUNDLE(
    coll,
    name='POS 80C.app',
    icon='assets/POS 80C.icns',
    bundle_identifier='com.tsdsolution.pos80c',
    info_plist={
        'CFBundleName': 'POS 80C',
        'CFBundleDisplayName': 'POS 80C',
        'CFBundleShortVersionString': '1.0.8',
        'CFBundleVersion': '1.0.8',
        'NSHumanReadableCopyright': 'Copyright © 2026 @earsokchan · www.earsokchan.dev',
    },
)

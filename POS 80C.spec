# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['pos80_printer_app.py'],
    pathex=[],
    binaries=[],
    datas=[('web', 'web'), ('assets/driver', 'assets/driver')],
    hiddenimports=['escpos.printer', 'usb.backend.libusb1'],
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
        'CFBundleShortVersionString': '1.0.6',
        'CFBundleVersion': '1.0.6',
        'NSHumanReadableCopyright': 'Copyright © 2026 @earsokchan · www.earsokchan.dev',
    },
)

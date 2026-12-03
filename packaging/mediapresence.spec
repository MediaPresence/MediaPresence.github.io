# PyInstaller spec — 単一 EXE (MediaPresence.exe), windowed.
# 実行: python -m PyInstaller packaging/mediapresence.spec
# Windows 11 / Python 3.10+
import os

from PyInstaller.utils.hooks import collect_all, collect_data_files  # noqa: F401

ROOT = os.path.dirname(os.path.abspath(SPECPATH))  # packaging ディレクトリの親

block_cipher = None

datas = []
binaries = []
hiddenimports = [
    "pystray", "PIL", "PIL.Image", "PIL.ImageDraw",
    "winsdk", "winsdk.windows", "winsdk.windows.media", "winsdk.windows.media.control",
    "winsdk.windows.storage", "winsdk.windows.storage.streams",
    "customtkinter", "darkdetect",
    "win32pipe", "win32file", "win32api", "win32con", "win32clipboard", "winreg", "pywintypes",
    "pycaw", "pycaw.pycaw", "comtypes", "comtypes.client", "comtypes.automation",
    "media_presence", "media_presence.gui", "media_presence.gui.app_window", "media_presence.gui.tray",
    "media_presence.media", "media_presence.media.gsmtc", "media_presence.media.artwork", "media_presence.media.models",
    "media_presence.__main__", "media_presence.discord", "media_presence.discord.ipc", "media_presence.discord.activity", "media_presence.discord.presence",
    "media_presence.windows", "media_presence.windows.autostart",
    "media_presence.gui.mini_player", "media_presence.history",
    "media_presence.hotkeys", "media_presence.lyrics", "media_presence.integrations",
    "media_presence.updater", "zipfile", "hashlib", "hmac", "urllib.request",
    "media_presence.media.control", "media_presence.media.volume",
    "media_presence.media.builtin_player", "media_presence.media.resume",
    "media_presence.windows.single_instance",
]

for pkg in ("winsdk", "customtkinter", "pystray", "pycaw", "comtypes"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# バンドル資源
datas += [(os.path.join(ROOT, "assets"), "assets")]

a = Analysis(
    [os.path.join(ROOT, "packaging", "entry.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "torch", "numpy", "pandas", "matplotlib", "scipy", "sklearn",
        "PyQt5", "PyQt6", "PySide2", "PySide6", "kivy",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

icon_path = os.path.join(ROOT, "assets", "icon.ico")

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="MediaPresence",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path if os.path.exists(icon_path) else None,
    onefile=True,
)


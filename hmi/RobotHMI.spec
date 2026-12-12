# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec: tek dosya Windows .exe  ->  dist\RobotHMI.exe
# pyqtgraph kendi PyInstaller kancasını sağlar; elle submodule toplamaya gerek yok.

# esptool: "RobotHMI.exe --esptool …" ile firmware yükleme (robot_hmi/flasher.py)
hiddenimports = ["serial.tools.list_ports", "PySide6.QtSvg", "esptool", "esptool.targets"]

excludes = [
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.Qt3DCore",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel", "PySide6.QtMultimedia",
    "PySide6.QtNetwork", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtPdf",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtSql", "PySide6.QtDesigner",
    "pyqtgraph.opengl", "pyqtgraph.examples", "OpenGL",
    "tkinter", "PyQt5", "PyQt6", "matplotlib", "IPython", "pytest", "scipy", "ziglang",
]

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    datas=[("robot_hmi/assets", "robot_hmi/assets")],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="RobotHMI",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="robot_hmi/assets/app.ico",
    version="version_info.txt",
)

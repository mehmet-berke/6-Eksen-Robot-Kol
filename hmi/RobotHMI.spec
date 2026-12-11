# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec: tek dosya Windows .exe  ->  dist\RobotHMI.exe
# pyqtgraph kendi PyInstaller kancasını sağlar; elle submodule toplamaya gerek yok.

hiddenimports = ["serial.tools.list_ports"]

excludes = [
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.Qt3DCore",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtMultimedia",
    "PySide6.QtNetwork", "PySide6.QtBluetooth", "PySide6.QtPositioning",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtSql", "PySide6.QtPdf",
    "pyqtgraph.opengl", "pyqtgraph.examples", "OpenGL",
    "tkinter", "PyQt5", "PyQt6", "matplotlib", "IPython", "pytest", "scipy",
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
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon=None,
)

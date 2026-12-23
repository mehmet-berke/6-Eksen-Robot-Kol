# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec: tek dosya Windows .exe  ->  dist\RobotHMI.exe
# pyqtgraph kendi PyInstaller kancasını sağlar; elle submodule toplamaya gerek yok.

# esptool: "RobotHMI.exe --esptool …" ile firmware yükleme (robot_hmi/flasher.py)
# esptool stub JSON dosyaları (targets/stub_flasher/) olmazsa "Flasher stub data is missing" hatası verir.
from PyInstaller.utils.hooks import collect_data_files
esptool_datas = collect_data_files("esptool")
# QtAwesome ikon fontları (.ttf + charmap .json) pakette olmalı; yoksa ikonlar SVG yedeğine düşer.
qta_datas = collect_data_files("qtawesome")
# certifi kök sertifikaları (cacert.pem): güncelleyici Windows deposunda eksik kök olsa da GitHub'a bağlanabilsin.
certifi_datas = collect_data_files("certifi")
# v1.12 animasyon bileşenleri: QFluentWidgets (ilerleme çubuğu/halkası) ve superqt (kayan anahtar).
# Paket bulunamazsa arayüz yerleşik Qt yedeğine düşer (robot_hmi/ui/addons.py), çökmez.
fluent_datas = collect_data_files("qfluentwidgets") + collect_data_files("superqt")

hiddenimports = ["serial.tools.list_ports", "PySide6.QtSvg", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "esptool", "esptool.targets", "qtawesome", "qtpy", "certifi", "qfluentwidgets", "superqt"]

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
    datas=[("robot_hmi/assets", "robot_hmi/assets")] + esptool_datas + qta_datas + certifi_datas + fluent_datas,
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

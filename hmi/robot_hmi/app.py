from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler

from .config import APP_NAME, VERSION, data_dir
from .controller import RobotController
from .kinematics import load_model
from .store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore


def _setup_logging() -> logging.Logger:
    d = os.path.join(data_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    log = logging.getLogger("robot_hmi")
    log.setLevel(logging.INFO)
    if not log.handlers:
        h = RotatingFileHandler(os.path.join(d, "hmi.log"), maxBytes=1_000_000, backupCount=5, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s: %(message)s"))
        log.addHandler(h)
    return log


def main(argv=None) -> int:
    # Firmware yükleme: paketlenmiş exe'nin içinde Python yorumlayıcısı yok, bu yüzden exe
    # kendini `--esptool …` ile çağırır ve esptool o süreçte çalışır (flasher.esptool_prefix).
    raw = sys.argv[1:] if argv is None else list(argv)
    if raw and raw[0] == "--esptool":
        from .flasher import esptool_main
        return esptool_main(raw[1:])

    ap = argparse.ArgumentParser(description=f"{APP_NAME} (Prototip 1, J1-J3)")
    ap.add_argument("--mock", action="store_true", help="açılışta MOCK simülatörüne bağlan")
    ap.add_argument("--version", action="version", version=VERSION)
    args = ap.parse_args(argv)

    log = _setup_logging()
    log.info("%s v%s başlıyor", APP_NAME, VERSION)

    from PySide6.QtWidgets import QApplication
    from .ui import theme
    from .ui.icons import app_icon
    from .ui.main_window import MainWindow

    lv = {"info": logging.INFO, "ok": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}
    events = EventBuffer(sink=lambda level, text: log.log(lv.get(level, logging.INFO), "olay: %s", text))
    store, ring, logbuf = RobotStateStore(), RingBuffer(), LogBuffer()
    ctl = RobotController(store, ring, logbuf, events, load_model())
    ctl.start()

    def fail_safe(desc, exc_info):
        log.error(desc, exc_info=exc_info)
        try:
            ctl.estop()
            events.add("error", f"Beklenmeyen hata ({exc_info[0].__name__}): acil duruş gönderildi. "
                                f"Ayrıntı: logs\\hmi.log")
        except Exception:
            pass

    sys.excepthook = lambda et, ev, tb: fail_safe("Yakalanmayan hata", (et, ev, tb))
    threading.excepthook = lambda a: fail_safe(f"Thread hatası ({a.thread.name if a.thread else '?'})",
                                               (a.exc_type, a.exc_value, a.exc_traceback))

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RobotKol.HMI")  # görev çubuğu simgesi
        except Exception:
            pass
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setStyle("Fusion")
    # Fusion'ın varsayılan paleti AÇIK: QSS kuralı olmayan bir bileşen (ör. QTextBrowser gövdesi)
    # açık zemin + açık metin alıp okunmaz hale geliyordu. Palet de koyuya çekilir.
    app.setPalette(theme.dark_palette())
    app.setStyleSheet(theme.STYLESHEET)
    app.setWindowIcon(app_icon())
    # Açılış ekranı (v1.13): kol logosu çizilerek belirir; ROBOT_HMI_NO_SPLASH=1 ile kapatılır.
    splash = None
    if os.environ.get("ROBOT_HMI_NO_SPLASH") != "1":
        try:
            from .ui.motion import Splash
            splash = Splash(APP_NAME, VERSION)
            splash.run(600)
        except Exception:  # noqa: BLE001 (süs: açılışı asla engellemesin)
            splash = None
    win = MainWindow(store, ring, logbuf, ctl, events)
    win.show()
    if splash is not None:
        splash.finish(win)
    if args.mock:
        idx = win.port_combo.findData("MOCK")
        win.port_combo.setCurrentIndex(max(0, idx))
        win._toggle_connect()
    rc = app.exec()
    log.info("çıkış (%s)", rc)
    return rc

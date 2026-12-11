from __future__ import annotations
import argparse
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtWidgets import QApplication

from .controller import RobotController
from .store import LogBuffer, RingBuffer, RobotStateStore
from .ui import theme
from .ui.main_window import MainWindow


def _log_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.local/share")
    d = os.path.join(base, "RobotHMI", "logs")
    os.makedirs(d, exist_ok=True)
    return d


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robot Kol HMI (Prototip 1, J1-J3)")
    ap.add_argument("--mock", action="store_true", help="açılışta MOCK simülatörüne bağlan")
    args = ap.parse_args(argv)

    log = logging.getLogger("robot_hmi")
    log.setLevel(logging.INFO)
    log.addHandler(RotatingFileHandler(os.path.join(_log_dir(), "hmi.log"), maxBytes=1_000_000, backupCount=5,
                                       encoding="utf-8"))

    store, ring, logbuf = RobotStateStore(), RingBuffer(), LogBuffer()
    ctl = RobotController(store, ring, logbuf)
    ctl.start()

    def hook(et, ev, tb):                       # yakalanmayan exception: logla + donanıma acil duruş dene
        log.error("Yakalanmayan hata", exc_info=(et, ev, tb))
        try:
            ctl.estop()
        except Exception:
            pass
        sys.__excepthook__(et, ev, tb)
    sys.excepthook = hook

    app = QApplication(sys.argv[:1])
    app.setStyleSheet(theme.STYLESHEET)
    win = MainWindow(store, ring, logbuf, ctl)
    win.show()
    if args.mock:
        win._toggle_connect()
    return app.exec()

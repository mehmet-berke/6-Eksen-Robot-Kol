from __future__ import annotations
import threading

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow,
                               QPlainTextEdit, QPushButton, QSlider, QSplitter, QVBoxLayout, QWidget)

from ..config import JOINTS, N_JOINTS, UI_FPS, LATCHED_STATES
from ..controller import RobotController
from ..store import LogBuffer, RingBuffer, RobotStateStore
from ..transport import MockRobotTransport, SerialTransport, list_serial_ports
from . import theme
from .widgets import JointRow

MOCK_LABEL = "MOCK (simülasyon, donanımsız)"


class GlobalKeyFilter(QObject):
    """Global E-Stop: Esc her zaman, Space metin girişi dışında."""

    def __init__(self, on_estop):
        super().__init__()
        self._on_estop = on_estop

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress and isinstance(ev, QKeyEvent):
            key = ev.key()
            if key == Qt.Key_Escape or key == Qt.Key_Space:
                if key == Qt.Key_Space:
                    fw = QApplication.focusWidget()
                    if isinstance(fw, (QLineEdit, QAbstractSpinBox)):
                        return False                       # konsolda/alanda boşluk yazılabilsin
                if not ev.isAutoRepeat():
                    self._on_estop()
                return True
        return False


class MainWindow(QMainWindow):
    def __init__(self, store: RobotStateStore, ring: RingBuffer, log: LogBuffer, ctl: RobotController):
        super().__init__()
        self.store, self.ring, self.log, self.ctl = store, ring, log, ctl
        self.setWindowTitle("Robot Kol HMI  |  Prototip 1 (J1–J3)")
        self.resize(1280, 780)
        self._log_count = 0
        self._alarm_key = ()
        self._last_fsm_alarm = None
        self._connecting = False

        root = QWidget(); root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        v.addWidget(self._build_topbar())

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_left())
        split.addWidget(self._build_right())
        split.setStretchFactor(0, 0); split.setStretchFactor(1, 1)
        split.setSizes([470, 800])
        body = QWidget(); bl = QVBoxLayout(body); bl.setContentsMargins(10, 10, 10, 10); bl.addWidget(split)
        v.addWidget(body, 1)

        self._build_menu()
        self.statusBar().showMessage("Hazır. Port seçip Bağlan'a bas ya da MOCK ile dene.")

        self._key_filter = GlobalKeyFilter(self.do_estop)
        QApplication.instance().installEventFilter(self._key_filter)
        QApplication.instance().applicationStateChanged.connect(self._on_app_state)

        self._ui_timer = QTimer(self); self._ui_timer.setInterval(int(1000 / UI_FPS))
        self._ui_timer.timeout.connect(self.refresh); self._ui_timer.start()
        self._port_timer = QTimer(self); self._port_timer.setInterval(2000)
        self._port_timer.timeout.connect(self._scan_ports); self._port_timer.start()
        self._scan_ports()

    # ------------------------------------------------------------------ üst bar
    def _build_topbar(self) -> QFrame:
        bar = QFrame(); bar.setObjectName("topbar")
        h = QHBoxLayout(bar); h.setContentsMargins(12, 8, 12, 8); h.setSpacing(12)
        h.addWidget(self._dim("Port"))
        self.port_combo = QComboBox(); self.port_combo.setMinimumWidth(210)
        h.addWidget(self.port_combo)
        self.btn_connect = QPushButton("Bağlan"); self.btn_connect.clicked.connect(self._toggle_connect)
        h.addWidget(self.btn_connect)
        self.lbl_fsm = QLabel("DISCONNECTED"); self.lbl_fsm.setObjectName("badge"); self.lbl_fsm.setMinimumWidth(130)
        self.lbl_fsm.setAlignment(Qt.AlignCenter)
        h.addWidget(self._dim("Durum")); h.addWidget(self.lbl_fsm)
        self.lbl_hz = self._dim("— Hz"); h.addWidget(self.lbl_hz)
        h.addStretch(1)
        h.addWidget(self._dim("Hız çarpanı"))
        self.speed = QSlider(Qt.Horizontal); self.speed.setRange(10, 100); self.speed.setValue(100)
        self.speed.setFixedWidth(160); self.speed.valueChanged.connect(self._on_speed)
        self.lbl_speed = QLabel("%100"); self.lbl_speed.setMinimumWidth(44)
        h.addWidget(self.speed); h.addWidget(self.lbl_speed)
        self.btn_estop = QPushButton("E-STOP\n(Space / Esc)"); self.btn_estop.setObjectName("estop")
        self.btn_estop.clicked.connect(self.do_estop)
        self.btn_estop.setFocusPolicy(Qt.NoFocus)
        h.addWidget(self.btn_estop)
        return bar

    def _dim(self, text: str) -> QLabel:
        l = QLabel(text); l.setObjectName("dim"); return l

    # ------------------------------------------------------------------ sol panel
    def _build_left(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)

        g = QGroupBox("Eklem Jog  (basılı tut: hareket, bırak: dur)")
        gl = QVBoxLayout(g)
        self.rows = []
        for i, j in enumerate(JOINTS):
            row = JointRow(j); self.rows.append(row)
            for btn, d in ((row.minus, -1), (row.plus, +1)):
                btn.tick.connect(lambda i=i, d=d, b=btn: self._jog_tick(i, d, b))
                btn.released_hold.connect(self.ctl.stop)
                btn.setFocusPolicy(Qt.NoFocus)
            gl.addWidget(row)
        v.addWidget(g)

        c = QGroupBox("Kontrol"); cl = QGridLayout(c)
        self.btn_enable = QPushButton("Motorlar: KAPALI"); self.btn_enable.setCheckable(True)
        self.btn_enable.clicked.connect(lambda on: self.ctl.set_enable(on))
        self.btn_zero = QPushButton("ZERO (bu pozu 0° yap)"); self.btn_zero.clicked.connect(self._do_zero)
        self.btn_stop = QPushButton("STOP"); self.btn_stop.clicked.connect(self.ctl.stop)
        self.btn_clear = QPushButton("CLEAR FAULT"); self.btn_clear.clicked.connect(self.ctl.clear_fault)
        cl.addWidget(self.btn_enable, 0, 0); cl.addWidget(self.btn_zero, 0, 1)
        cl.addWidget(self.btn_stop, 1, 0); cl.addWidget(self.btn_clear, 1, 1)
        hint = self._dim("Homing: motorları aç → kolu jog ile sıfır pozisyona getir → ZERO.\n"
                         "ZERO öncesi yazılım limitleri ve MoveJ devre dışıdır.")
        hint.setWordWrap(True); cl.addWidget(hint, 2, 0, 1, 2)
        v.addWidget(c)

        m = QGroupBox("Eklem Hedefi (MoveJ)"); ml = QGridLayout(m)
        self.spins = []
        for i, j in enumerate(JOINTS):
            ml.addWidget(QLabel(j.key), i, 0)
            sp = QDoubleSpinBox(); sp.setRange(j.min_deg, j.max_deg); sp.setDecimals(2); sp.setSuffix("°")
            sp.setSingleStep(1.0); self.spins.append(sp); ml.addWidget(sp, i, 1)
        b1 = QPushButton("Mevcut konumu al"); b1.clicked.connect(self._copy_current)
        self.btn_go = QPushButton("Git (MoveJ)"); self.btn_go.clicked.connect(self._do_move)
        ml.addWidget(b1, N_JOINTS, 0, 1, 1); ml.addWidget(self.btn_go, N_JOINTS, 1, 1, 1)
        self.lbl_move = self._dim(""); self.lbl_move.setWordWrap(True)
        ml.addWidget(self.lbl_move, N_JOINTS + 1, 0, 1, 2)
        v.addWidget(m)
        v.addStretch(1)
        return w

    # ------------------------------------------------------------------ sağ panel
    def _build_right(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)

        g = QGroupBox("Canlı Eklem Açıları (son 10 sn)"); gl = QVBoxLayout(g)
        self.plot = pg.PlotWidget(background="#14161a")
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.setLabel("left", "derece"); self.plot.setLabel("bottom", "saniye")
        self.plot.addLegend(offset=(10, 10))
        self.plot.setXRange(-10, 0, padding=0)
        self.plot.setMouseEnabled(False, False)
        self.curves = [self.plot.plot(pen=pg.mkPen(c, width=2), name=j.key)
                       for c, j in zip(theme.SERIES, JOINTS)]
        gl.addWidget(self.plot)
        v.addWidget(g, 3)

        lower = QHBoxLayout()
        a = QGroupBox("Alarmlar (kilitli)"); al = QVBoxLayout(a)
        self.alarm_list = QListWidget(); al.addWidget(self.alarm_list)
        lower.addWidget(a, 1)
        c = QGroupBox("Seri Konsol"); cl = QVBoxLayout(c)
        self.console = QPlainTextEdit(); self.console.setReadOnly(True); self.console.setMaximumBlockCount(500)
        self.cmd_line = QLineEdit(); self.cmd_line.setPlaceholderText("Komut yaz (örn. STAT, SPEED 50) ve Enter")
        self.cmd_line.returnPressed.connect(self._console_send)
        cl.addWidget(self.console); cl.addWidget(self.cmd_line)
        lower.addWidget(c, 2)
        v.addLayout(lower, 2)
        return w

    def _build_menu(self):
        m = self.menuBar().addMenu("Simülasyon (MOCK)")
        self.act_drop = QAction("Heartbeat'i düşür (watchdog testi)", self, checkable=True)
        self.act_drop.toggled.connect(self._mock_drop_hb)
        self.act_cable = QAction("Kabloyu çek (bağlantı kopması)", self)
        self.act_cable.triggered.connect(self._mock_pull)
        m.addAction(self.act_drop); m.addAction(self.act_cable)

    # ------------------------------------------------------------------ eylemler
    def do_estop(self):
        self.ctl.estop()
        self.statusBar().showMessage("E-STOP gönderildi. Devam için sebebi gider ve CLEAR FAULT'a bas.")

    def _on_app_state(self, state):
        if state != Qt.ApplicationActive:
            self._release_all()

    def changeEvent(self, ev):
        if ev.type() == QEvent.ActivationChange and not self.isActiveWindow():
            self._release_all()                                   # WindowFocusOut -> CMD_STOP
        super().changeEvent(ev)

    def _release_all(self):
        for r in self.rows:
            r.minus.force_release(); r.plus.force_release()

    def _jog_tick(self, i: int, d: int, btn):
        res = self.ctl.jog(i, d)
        if not res.ok:
            self.statusBar().showMessage(f"Jog engellendi: {res.reason}")
            btn.force_release()

    def _on_speed(self, v: int):
        self.lbl_speed.setText(f"%{v}")
        self.ctl.set_speed(v)

    def _do_zero(self):
        self.ctl.zero()
        self.statusBar().showMessage("ZERO gönderildi: mevcut poz 0° kabul edildi.")

    def _copy_current(self):
        for sp, a in zip(self.spins, self.store.snapshot().angles):
            sp.setValue(a)

    def _do_move(self):
        r = self.ctl.move_j([sp.value() for sp in self.spins])
        self.statusBar().showMessage("MoveJ gönderildi." if r.ok else f"MoveJ engellendi: {r.reason}")

    def _console_send(self):
        txt = self.cmd_line.text().strip()
        self.cmd_line.clear()
        if not txt:
            return
        head = txt.split()[0].upper()
        if head == "MOVEJ":                                       # hareket komutları Safety Gate'ten geçer
            try:
                vals = [float(x) for x in txt.split()[1:]]
            except ValueError:
                self.statusBar().showMessage("MOVEJ argümanları sayı olmalı"); return
            r = self.ctl.move_j(vals)
            if not r.ok:
                self.statusBar().showMessage(f"MoveJ engellendi: {r.reason}")
        elif head in ("JOG", "ESTOP"):
            if head == "ESTOP":
                self.do_estop()
            else:
                self.statusBar().showMessage("Jog için arayüzdeki basılı-tut butonlarını kullan (dead-man).")
        else:
            self.ctl.send_raw(txt)

    # ------------------------------------------------------------------ bağlantı
    def _scan_ports(self):
        if self.ctl.store.snapshot().connected:
            return
        cur = self.port_combo.currentText()
        ports = [MOCK_LABEL] + list_serial_ports()
        if [self.port_combo.itemText(i) for i in range(self.port_combo.count())] != ports:
            self.port_combo.blockSignals(True)
            self.port_combo.clear(); self.port_combo.addItems(ports)
            if cur in ports:
                self.port_combo.setCurrentText(cur)
            elif len(ports) > 1:
                self.port_combo.setCurrentIndex(1)               # gerçek port varsa onu seç
            self.port_combo.blockSignals(False)

    def _toggle_connect(self):
        if self.store.snapshot().connected:
            self.ctl.stop()
            self.ctl.disconnect()
            self.statusBar().showMessage("Bağlantı kapatıldı.")
            return
        if self._connecting:
            return
        sel = self.port_combo.currentText()
        tr = MockRobotTransport() if sel == MOCK_LABEL else SerialTransport(sel)
        self._connecting = True
        self.btn_connect.setEnabled(False)
        self.statusBar().showMessage(f"{sel} bağlanıyor…")

        def work():                                               # seri port açma UI thread'inde yapılmaz
            self.ctl.connect(tr)
            self._connecting = False
        threading.Thread(target=work, daemon=True).start()

    def _mock_drop_hb(self, on: bool):
        t = self.ctl.transport
        if isinstance(t, MockRobotTransport):
            t.drop_heartbeat = on

    def _mock_pull(self):
        t = self.ctl.transport
        if isinstance(t, MockRobotTransport):
            t.pull_cable()

    # ------------------------------------------------------------------ yenileme (30 FPS)
    def refresh(self):
        s = self.store.snapshot()
        v = self.ctl.validator
        latched = s.fsm in LATCHED_STATES or bool(s.alarms)

        # üst bar
        self.btn_connect.setText("Bağlantıyı Kes" if s.connected else "Bağlan")
        self.btn_connect.setEnabled(not self._connecting)
        self.port_combo.setEnabled(not s.connected)
        self.lbl_fsm.setText(s.fsm)
        alarm = s.fsm in LATCHED_STATES
        if self.lbl_fsm.property("alarm") != alarm:
            self.lbl_fsm.setProperty("alarm", alarm)
            self.lbl_fsm.style().unpolish(self.lbl_fsm); self.lbl_fsm.style().polish(self.lbl_fsm)
        self.lbl_hz.setText(f"{s.tlm_hz:.0f} Hz" if s.connected else "— Hz")
        if self.speed.value() != s.speed_pct and not self.speed.isSliderDown():
            pass                                                  # slider kullanıcı girişi esas

        # eklemler
        for i, row in enumerate(self.rows):
            row.set_angle(s.angles[i])
            row.minus.setEnabled(v.check_jog(s, i, -1).ok)
            row.plus.setEnabled(v.check_jog(s, i, +1).ok)

        # kontrol
        self.btn_enable.setEnabled(s.connected and not latched)
        if self.btn_enable.isChecked() != s.enabled:
            self.btn_enable.setChecked(s.enabled)
        self.btn_enable.setText("Motorlar: AÇIK" if s.enabled else "Motorlar: KAPALI")
        self.btn_zero.setEnabled(s.connected and s.enabled and not latched)
        self.btn_stop.setEnabled(s.connected)
        self.btn_clear.setEnabled(s.connected and latched)
        chk = v.check_move(s, [sp.value() for sp in self.spins])
        self.btn_go.setEnabled(chk.ok)
        self.lbl_move.setText("" if chk.ok else f"Engel: {chk.reason}")
        self.act_drop.setEnabled(isinstance(self.ctl.transport, MockRobotTransport))
        self.act_cable.setEnabled(isinstance(self.ctl.transport, MockRobotTransport))

        # alarmlar
        key = tuple((a.code, a.text) for a in s.alarms)
        if key != self._alarm_key:
            self._alarm_key = key
            self.alarm_list.clear()
            for a in s.alarms:
                self.alarm_list.addItem(f"⚠ {a.text}")

        # konsol
        self._log_count, lines = self.log.since(self._log_count)
        for ln in lines:
            self.console.appendPlainText(ln)

        # grafik
        data = self.ring.latest(500)
        if len(data):
            x = data[:, 0] - data[-1, 0]
            for k, c in enumerate(self.curves):
                c.setData(x, data[:, 1 + k])

        if s.last_error:
            self.statusBar().showMessage(s.last_error)

    def closeEvent(self, ev):
        self.ctl.stop()
        self.ctl.shutdown()
        super().closeEvent(ev)

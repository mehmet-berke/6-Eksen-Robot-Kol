from __future__ import annotations
import threading

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QPlainTextEdit, QPushButton,
                               QSlider, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from ..config import JOINTS, N_JOINTS, UI_FPS, LATCHED_STATES
from ..controller import RobotController
from ..kinematics import load_model
from ..store import LogBuffer, RingBuffer, RobotStateStore
from ..transport import MockRobotTransport, SerialTransport, list_serial_ports
from . import theme
from .viewer3d import Viewer3D
from .widgets import JointRow, StatusLed

MOCK_LABEL = "MOCK — simülatör (donanımsız)"

# FSM durum -> ekran rengi (nötr çalışma, yalnızca dikkat/alarm renkli)
STATE_COLOR = {
    "DISCONNECTED": theme.TEXT_FAINT,
    "BOOT": theme.WARN,
    "NEEDS_HOME": theme.WARN,
    "READY": theme.TEXT,
    "MOVING": theme.ACCENT,
    "PAUSED": theme.WARN,
    "FAULT_COMM": theme.ALARM,
    "ESTOP": theme.ALARM,
}


class GlobalKeyFilter(QObject):
    """Global E-Stop: Esc her zaman, Space metin girişi dışında."""

    def __init__(self, on_estop):
        super().__init__()
        self._on_estop = on_estop

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress and isinstance(ev, QKeyEvent):
            key = ev.key()
            if key in (Qt.Key_Escape, Qt.Key_Space):
                if key == Qt.Key_Space and isinstance(QApplication.focusWidget(),
                                                      (QLineEdit, QAbstractSpinBox)):
                    return False
                if not ev.isAutoRepeat():
                    self._on_estop()
                return True
        return False


class MainWindow(QMainWindow):
    def __init__(self, store: RobotStateStore, ring: RingBuffer, log: LogBuffer, ctl: RobotController):
        super().__init__()
        self.store, self.ring, self.log, self.ctl = store, ring, log, ctl
        self.model = load_model()
        self.setWindowTitle("Robot Kol HMI  ·  Prototip 1 (J1–J3)")
        self.resize(1340, 840)
        self._log_count = 0
        self._alarm_key = None
        self._connecting = False

        root = QWidget(); root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        v.addWidget(self._build_topbar())

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(10)
        split.addWidget(self._build_left())
        split.addWidget(self._build_right())
        split.setStretchFactor(0, 0); split.setStretchFactor(1, 1)
        split.setSizes([500, 820])
        body = QWidget(); bl = QVBoxLayout(body); bl.setContentsMargins(14, 12, 14, 10); bl.addWidget(split)
        v.addWidget(body, 1)

        self._build_menu()

        self._key_filter = GlobalKeyFilter(self.do_estop)
        QApplication.instance().installEventFilter(self._key_filter)
        QApplication.instance().applicationStateChanged.connect(self._on_app_state)

        self._speed_send = QTimer(self); self._speed_send.setSingleShot(True); self._speed_send.setInterval(90)
        self._speed_send.timeout.connect(lambda: self.ctl.set_speed(self.speed.value()))

        self._ui_timer = QTimer(self); self._ui_timer.setInterval(int(1000 / UI_FPS))
        self._ui_timer.timeout.connect(self.refresh); self._ui_timer.start()
        self._port_timer = QTimer(self); self._port_timer.setInterval(2000)
        self._port_timer.timeout.connect(self._scan_ports); self._port_timer.start()
        self._scan_ports()
        self._flash("Hazır. Port seçip Bağlan'a basın; donanımsız denemek için MOCK seçin.")

    # ================================================================= üst bar
    def _build_topbar(self) -> QFrame:
        bar = QFrame(); bar.setObjectName("topbar")
        h = QHBoxLayout(bar); h.setContentsMargins(14, 10, 14, 10); h.setSpacing(12)

        h.addWidget(self._cap("PORT"))
        self.port_combo = QComboBox(); self.port_combo.setMinimumWidth(230)
        h.addWidget(self.port_combo)
        self.btn_connect = QPushButton("Bağlan"); self.btn_connect.setObjectName("primary")
        self.btn_connect.setMinimumWidth(130); self.btn_connect.clicked.connect(self._toggle_connect)
        h.addWidget(self.btn_connect)
        h.addWidget(self._vsep())

        self.led_conn = StatusLed("Bağlı değil")
        self.led_motor = StatusLed("Motor kapalı")
        self.led_home = StatusLed("Homing yok")
        leds = QVBoxLayout(); leds.setSpacing(3); leds.setContentsMargins(0, 0, 0, 0)
        r1 = QHBoxLayout(); r1.setSpacing(16); r1.addWidget(self.led_conn); r1.addWidget(self.led_motor)
        r1.addWidget(self.led_home); r1.addStretch(1)
        leds.addLayout(r1)
        self.lbl_state = QLabel("DISCONNECTED"); self.lbl_state.setObjectName("statetext")
        leds.addWidget(self.lbl_state)
        h.addLayout(leds)

        h.addWidget(self._vsep())
        tl = QVBoxLayout(); tl.setSpacing(1)
        tl.addWidget(self._cap("TELEMETRİ"))
        self.lbl_hz = QLabel("—"); self.lbl_hz.setObjectName("dim")
        tl.addWidget(self.lbl_hz)
        h.addLayout(tl)

        h.addStretch(1)

        sp = QVBoxLayout(); sp.setSpacing(2)
        cap = QHBoxLayout(); cap.addWidget(self._cap("HIZ ÇARPANI")); cap.addStretch(1)
        self.lbl_speed = QLabel("%100"); self.lbl_speed.setObjectName("dim")
        cap.addWidget(self.lbl_speed)
        sp.addLayout(cap)
        self.speed = QSlider(Qt.Horizontal); self.speed.setRange(10, 100); self.speed.setValue(100)
        self.speed.setFixedWidth(190); self.speed.setFocusPolicy(Qt.NoFocus)
        self.speed.valueChanged.connect(self._on_speed)
        sp.addWidget(self.speed)
        h.addLayout(sp)

        self.btn_estop = QPushButton("E-STOP\nSpace · Esc"); self.btn_estop.setObjectName("estop")
        self.btn_estop.setFocusPolicy(Qt.NoFocus); self.btn_estop.clicked.connect(self.do_estop)
        h.addWidget(self.btn_estop)
        return bar

    def _cap(self, t: str) -> QLabel:
        l = QLabel(t); l.setObjectName("h"); return l

    def _vsep(self) -> QFrame:
        f = QFrame(); f.setObjectName("sep"); f.setFrameShape(QFrame.VLine); return f

    # ================================================================= sol panel
    def _build_left(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)

        g = QGroupBox("EKLEM JOG"); gl = QVBoxLayout(g); gl.setSpacing(2)
        hint = QLabel("Butonu basılı tutun: eklem döner · bırakın: durur")
        hint.setObjectName("faint"); gl.addWidget(hint)
        self.rows = []
        for i, j in enumerate(JOINTS):
            row = JointRow(j); self.rows.append(row)
            for btn, d in ((row.minus, -1), (row.plus, +1)):
                btn.tick.connect(lambda i=i, d=d, b=btn: self._jog_tick(i, d, b))
                btn.released_hold.connect(self.ctl.stop)
            gl.addWidget(row)
        v.addWidget(g)

        c = QGroupBox("KONTROL"); cl = QGridLayout(c); cl.setSpacing(8)
        self.btn_enable = QPushButton("Motorları Aç"); self.btn_enable.clicked.connect(self._toggle_enable)
        self.btn_zero = QPushButton("ZERO  ·  bu pozu sıfırla"); self.btn_zero.clicked.connect(self._do_zero)
        self.btn_stop = QPushButton("STOP"); self.btn_stop.clicked.connect(self.ctl.stop)
        self.btn_clear = QPushButton("CLEAR FAULT"); self.btn_clear.clicked.connect(self.ctl.clear_fault)
        cl.addWidget(self.btn_enable, 0, 0); cl.addWidget(self.btn_zero, 0, 1)
        cl.addWidget(self.btn_stop, 1, 0); cl.addWidget(self.btn_clear, 1, 1)
        tip = QLabel("Homing: motorları açın → kolu jog ile sıfır konuma getirin → ZERO.\n"
                     "ZERO verilene dek yazılım limitleri ve MoveJ devre dışıdır.")
        tip.setObjectName("faint"); tip.setWordWrap(True); cl.addWidget(tip, 2, 0, 1, 2)
        v.addWidget(c)

        m = QGroupBox("EKLEM HEDEFİ  ·  MoveJ"); ml = QGridLayout(m); ml.setSpacing(8)
        self.spins = []
        for i, j in enumerate(JOINTS):
            lab = QLabel(f"{j.key}  {j.name}"); ml.addWidget(lab, i, 0)
            sp = QDoubleSpinBox(); sp.setRange(j.min_deg, j.max_deg); sp.setDecimals(1)
            sp.setSuffix(" °"); sp.setSingleStep(1.0); sp.setMinimumWidth(130)
            self.spins.append(sp); ml.addWidget(sp, i, 1)
        b1 = QPushButton("Mevcut konumu al"); b1.clicked.connect(self._copy_current)
        self.btn_go = QPushButton("Git  ▶"); self.btn_go.setObjectName("primary")
        self.btn_go.clicked.connect(self._do_move)
        ml.addWidget(b1, N_JOINTS, 0); ml.addWidget(self.btn_go, N_JOINTS, 1)
        self.lbl_move = QLabel(""); self.lbl_move.setObjectName("faint"); self.lbl_move.setWordWrap(True)
        ml.addWidget(self.lbl_move, N_JOINTS + 1, 0, 1, 2)
        v.addWidget(m)

        k = QGroupBox("KARTEZYEN HEDEF  ·  ters kinematik"); kl = QGridLayout(k); kl.setSpacing(8)
        reach = self.model.max_reach() + self.model.h1
        self.xyz = []
        for i, (lab, lo, hi) in enumerate((("X", -reach, reach), ("Y", -reach, reach),
                                           ("Z", 0.0, reach))):
            kl.addWidget(QLabel(lab), i, 0)
            sp = QDoubleSpinBox(); sp.setRange(lo, hi); sp.setDecimals(0); sp.setSuffix(" mm")
            sp.setSingleStep(5.0); self.xyz.append(sp); kl.addWidget(sp, i, 1)
        kl.addWidget(QLabel("Dirsek"), N_JOINTS, 0)
        self.elbow = QComboBox(); self.elbow.addItems(["En yakın", "Yukarı", "Aşağı"])
        kl.addWidget(self.elbow, N_JOINTS, 1)
        bt = QPushButton("Mevcut TCP'yi al"); bt.clicked.connect(self._copy_tcp)
        self.btn_ik = QPushButton("Git  ·  IK ile ▶"); self.btn_ik.setObjectName("primary")
        self.btn_ik.clicked.connect(self._do_ik)
        kl.addWidget(bt, N_JOINTS + 1, 0); kl.addWidget(self.btn_ik, N_JOINTS + 1, 1)
        self.chk_ghost = QCheckBox("Hedefi 3B'de önizle (ghost)"); self.chk_ghost.setChecked(True)
        self.chk_ghost.toggled.connect(self._ghost_toggle)
        kl.addWidget(self.chk_ghost, N_JOINTS + 2, 0, 1, 2)
        self.lbl_ik = QLabel(""); self.lbl_ik.setObjectName("faint"); self.lbl_ik.setWordWrap(True)
        kl.addWidget(self.lbl_ik, N_JOINTS + 3, 0, 1, 2)
        v.addWidget(k)
        v.addStretch(1)
        return w

    # ================================================================= sağ panel
    def _build_right(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)

        self.tabs = QTabWidget()
        self.viewer = Viewer3D(self.model)
        tv = QWidget(); tv.setStyleSheet(f'background:{theme.CARD};border-radius:8px;')
        tvl = QVBoxLayout(tv); tvl.setContentsMargins(8, 8, 8, 6)
        tvl.addWidget(self.viewer)
        hint = QLabel("Sol-sürükle: döndür · tekerlek: yakınlaş · sağ-sürükle: kaydır")
        hint.setObjectName("faint"); tvl.addWidget(hint)
        self.tabs.addTab(tv, "3B Dijital İkiz")

        g = QGroupBox("CANLI EKLEM AÇILARI  ·  son 10 sn"); gl = QVBoxLayout(g)
        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget(background=theme.BG2)
        self.plot.showGrid(x=True, y=True, alpha=0.18)
        self.plot.setLabel("left", "derece", color=theme.TEXT_DIM)
        self.plot.setLabel("bottom", "saniye", color=theme.TEXT_DIM)
        self.plot.getAxis("left").setTextPen(theme.TEXT_DIM)
        self.plot.getAxis("bottom").setTextPen(theme.TEXT_DIM)
        self.plot.setXRange(-10, 0, padding=0.02)
        self.plot.setMouseEnabled(False, False)
        self.plot.setMenuEnabled(False)
        leg = self.plot.addLegend(offset=(10, 8), labelTextColor=theme.TEXT_DIM)
        self.curves = []
        for col, j in zip(theme.SERIES, JOINTS):
            cur = self.plot.plot(pen=pg.mkPen(col, width=2), name=f"{j.key} {j.name}")
            self.curves.append(cur)
        gl.addWidget(self.plot)
        self.tabs.addTab(g, "Açı Grafiği")
        self.tabs.currentChanged.connect(self._on_tab)
        v.addWidget(self.tabs, 3)

        lower = QHBoxLayout(); lower.setSpacing(10)
        a = QGroupBox("ALARMLAR  ·  kilitli"); al = QVBoxLayout(a)
        self.alarm_list = QListWidget(); al.addWidget(self.alarm_list)
        lower.addWidget(a, 2)

        c = QGroupBox("SERİ KONSOL"); cl = QVBoxLayout(c)
        self.console = QPlainTextEdit(); self.console.setReadOnly(True); self.console.setMaximumBlockCount(600)
        self.cmd_line = QLineEdit(); self.cmd_line.setPlaceholderText("Komut (STAT, SPEED 50, EN 1 …) · Enter")
        self.cmd_line.returnPressed.connect(self._console_send)
        cl.addWidget(self.console); cl.addWidget(self.cmd_line)
        lower.addWidget(c, 3)
        v.addLayout(lower, 2)
        return w

    def _build_menu(self):
        m = self.menuBar().addMenu("Simülasyon")
        self.act_drop = QAction("Heartbeat'i düşür  (watchdog testi)", self, checkable=True)
        self.act_drop.toggled.connect(self._mock_drop_hb)
        self.act_cable = QAction("Kabloyu çek  (bağlantı kopması testi)", self)
        self.act_cable.triggered.connect(self._mock_pull)
        m.addAction(self.act_drop); m.addAction(self.act_cable)

    # ================================================================= eylemler
    def _flash(self, msg: str):
        self.statusBar().showMessage(msg)

    def do_estop(self):
        self.ctl.estop()
        self._flash("E-STOP gönderildi. Devam için sebebi giderip CLEAR FAULT'a basın.")

    def _on_app_state(self, state):
        if state != Qt.ApplicationActive:
            self._release_all()

    def changeEvent(self, ev):
        if ev.type() == QEvent.ActivationChange and not self.isActiveWindow():
            self._release_all()
        super().changeEvent(ev)

    def _release_all(self):
        for r in self.rows:
            r.minus.force_release(); r.plus.force_release()

    def _jog_tick(self, i: int, d: int, btn):
        res = self.ctl.jog(i, d)
        if not res.ok:
            self._flash(f"Jog engellendi: {res.reason}")
            btn.force_release()

    def _on_speed(self, v: int):
        self.lbl_speed.setText(f"%{v}")
        self._speed_send.start()                 # kuyruğu doldurmamak için gönderimi geciktir

    def _toggle_enable(self):
        self.ctl.set_enable(not self.store.snapshot().enabled)

    def _do_zero(self):
        self.ctl.zero()
        self._flash("ZERO gönderildi: mevcut konum 0° kabul edildi.")

    def _copy_current(self):
        for sp, a in zip(self.spins, self.store.snapshot().angles):
            sp.setValue(a)

    def _do_move(self):
        targets = [sp.value() for sp in self.spins]
        r = self.ctl.move_j(targets)
        if r.ok:
            self._set_ghost(targets)
        self._flash("MoveJ gönderildi." if r.ok else f"MoveJ engellendi: {r.reason}")

    def _on_tab(self, idx: int):
        # 3B sekmesi görünür değilken animasyon zamanlayıcısını durdur (CPU)
        if idx == 0:
            self.viewer._timer.start()
        else:
            self.viewer._timer.stop()

    def _copy_tcp(self):
        t = self.model.tcp(self.store.snapshot().angles)
        for sp, val in zip(self.xyz, t):
            sp.setValue(val)

    def _set_ghost(self, deg):
        self.viewer.set_ghost(deg if (deg is not None and self.chk_ghost.isChecked()) else None)

    def _ghost_toggle(self, on: bool):
        if not on:
            self.viewer.set_ghost(None)

    def _do_ik(self):
        s = self.store.snapshot()
        target = [sp.value() for sp in self.xyz]
        mode = {0: "nearest", 1: "up", 2: "down"}[self.elbow.currentIndex()]
        sol = self.model.ik(target, s.angles, elbow=mode)
        if sol is None:
            self.lbl_ik.setText("⚠ Erişilemez veya eklem limiti dışı.")
            self._flash("IK: hedefe ulaşılamıyor."); return
        self._set_ghost(sol)
        self.lbl_ik.setText("Çözüm: " + "  ".join(f"{j.key} {a:+.1f}°" for j, a in zip(JOINTS, sol)))
        r = self.ctl.move_j(sol)
        if not r.ok:
            self._flash(f"IK çözüldü ama hareket engellendi: {r.reason}")
        else:
            self._flash("IK çözüldü, MoveJ gönderildi.")

    def _console_send(self):
        txt = self.cmd_line.text().strip()
        self.cmd_line.clear()
        if not txt:
            return
        head = txt.split()[0].upper()
        if head == "MOVEJ":
            try:
                vals = [float(x) for x in txt.split()[1:]]
            except ValueError:
                self._flash("MOVEJ argümanları sayı olmalı."); return
            r = self.ctl.move_j(vals)
            if not r.ok:
                self._flash(f"MoveJ engellendi: {r.reason}")
        elif head == "ESTOP":
            self.do_estop()
        elif head == "JOG":
            self._flash("Jog için panel butonlarını kullanın (dead-man gereği).")
        else:
            self.ctl.send_raw(txt)

    # ================================================================= bağlantı
    def _scan_ports(self):
        if self.store.snapshot().connected or self._connecting:
            return
        cur = self.port_combo.currentText()
        ports = [MOCK_LABEL] + list_serial_ports()
        if [self.port_combo.itemText(i) for i in range(self.port_combo.count())] != ports:
            self.port_combo.blockSignals(True)
            self.port_combo.clear(); self.port_combo.addItems(ports)
            if cur in ports:
                self.port_combo.setCurrentText(cur)
            elif len(ports) > 1:
                self.port_combo.setCurrentIndex(1)
            self.port_combo.blockSignals(False)

    def _toggle_connect(self):
        if self.store.snapshot().connected:
            self.ctl.stop(); self.ctl.disconnect()
            self._flash("Bağlantı kapatıldı.")
            return
        if self._connecting:
            return
        sel = self.port_combo.currentText()
        tr = MockRobotTransport() if sel == MOCK_LABEL else SerialTransport(sel)
        self._connecting = True
        self.btn_connect.setEnabled(False)
        self._flash(f"{sel} bağlanıyor…")

        def work():
            res = self.ctl.connect(tr)
            self._connecting = False
            if not res.ok:
                self._flash(f"Bağlanılamadı: {res.reason}")
        threading.Thread(target=work, daemon=True).start()

    def _mock_drop_hb(self, on: bool):
        t = self.ctl.transport
        if isinstance(t, MockRobotTransport):
            t.drop_heartbeat = on

    def _mock_pull(self):
        t = self.ctl.transport
        if isinstance(t, MockRobotTransport):
            t.pull_cable()

    # ================================================================= yenileme (30 FPS)
    def refresh(self):
        s = self.store.snapshot()
        v = self.ctl.validator
        latched = s.fsm in LATCHED_STATES or bool(s.alarms)

        # --- üst bar
        self.btn_connect.setText("Bağlantıyı Kes" if s.connected else "Bağlan")
        self.btn_connect.setEnabled(not self._connecting)
        self.port_combo.setEnabled(not s.connected and not self._connecting)
        self.led_conn.set(theme.OK_LED if s.connected else theme.IDLE_LED,
                          f"Bağlı · {s.port}" if s.connected else "Bağlı değil")
        self.led_motor.set(theme.OK_LED if s.enabled else theme.IDLE_LED,
                           "Motor açık" if s.enabled else "Motor kapalı")
        if not s.connected:
            self.led_home.set(theme.IDLE_LED, "Homing yok")
        else:
            self.led_home.set(theme.OK_LED if s.homed else theme.WARN,
                              "Homing tamam" if s.homed else "Homing gerek")
        self.lbl_state.setText(s.fsm)
        self.lbl_state.setStyleSheet(f"color:{STATE_COLOR.get(s.fsm, theme.TEXT)};"
                                     "font-size:14px;font-weight:700;letter-spacing:.5px;")
        self.lbl_hz.setText(f"{s.tlm_hz:.0f} Hz" if s.connected else "—")

        # --- eklemler
        for i, row in enumerate(self.rows):
            row.set_angle(s.angles[i])
            okm = v.check_jog(s, i, -1).ok
            okp = v.check_jog(s, i, +1).ok
            row.minus.setEnabled(okm); row.plus.setEnabled(okp)
            if s.connected and s.homed:
                j = JOINTS[i]
                row.set_at_limit(s.angles[i] <= j.min_deg + 0.1, s.angles[i] >= j.max_deg - 0.1)
            else:
                row.set_at_limit(False, False)

        # --- kontrol
        self.btn_enable.setEnabled(s.connected and not latched)
        self.btn_enable.setText("Motorları Kapat" if s.enabled else "Motorları Aç")
        self.btn_zero.setEnabled(s.connected and s.enabled and not latched)
        self.btn_stop.setEnabled(s.connected)
        self.btn_clear.setEnabled(s.connected and latched)
        chk = v.check_move(s, [sp.value() for sp in self.spins])
        self.btn_go.setEnabled(chk.ok)
        self.lbl_move.setText("" if chk.ok else f"⚠ {chk.reason}")
        self.btn_ik.setEnabled(s.connected and s.enabled and s.homed and not latched)

        # 3B dijital ikiz: canlı açılarla besle (motorlarla 1:1)
        self.viewer.set_angles(s.angles, s.connected)

        is_mock = isinstance(self.ctl.transport, MockRobotTransport)
        self.act_drop.setEnabled(is_mock); self.act_cable.setEnabled(is_mock)

        # --- alarmlar
        key = tuple((a.code, a.text) for a in s.alarms)
        if key != self._alarm_key:
            self._alarm_key = key
            self.alarm_list.clear()
            if s.alarms:
                for a in s.alarms:
                    it = QListWidgetItem(f"⚠  {a.text}")
                    it.setForeground(Qt.GlobalColor.red)
                    self.alarm_list.addItem(it)
            else:
                it = QListWidgetItem("Aktif alarm yok")
                it.setForeground(Qt.GlobalColor.gray)
                it.setFlags(Qt.NoItemFlags)
                self.alarm_list.addItem(it)

        # --- konsol
        self._log_count, lines = self.log.since(self._log_count)
        for ln in lines:
            self.console.appendPlainText(ln)

        # --- grafik
        data = self.ring.latest(500)
        if len(data):
            x = data[:, 0] - data[-1, 0]
            for k, cur in enumerate(self.curves):
                cur.setData(x, data[:, 1 + k])

        if s.last_error:
            self._flash(s.last_error)

    def closeEvent(self, ev):
        self.ctl.stop(); self.ctl.shutdown()
        super().closeEvent(ev)

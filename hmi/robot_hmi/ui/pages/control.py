"""Kontrol sayfası: 3B ikiz + hazırlık rehberi + jog + MoveJ / Kartezyen hedef."""
from __future__ import annotations

from dataclasses import replace
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSlider, QSplitter, QTabWidget, QVBoxLayout, QWidget)

import numpy as np

from ...collision import check_path
from ...config import JOINTS, N_JOINTS, grip_us_to_deg
from ...kinematics import save_model
from ...program import ARRIVE_TOL_DEG
from .. import icons, theme
from ..viewer3d import Viewer3D
from ..widgets import Card, CartRow, JogButton, JointRow, Segmented, hsep, label, set_css, set_role
from .base import Ctx, Page

STEP_SIZES = (None, 0.1, 1.0, 5.0)           # derece
XYZ_STEPS = (None, 1.0, 5.0, 20.0)           # mm


class SetupStep(QWidget):
    def __init__(self, num: int, title: str, hint: str, action: str, action2: str = ""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.badge = QLabel(str(num))
        self.badge.setFixedSize(26, 26)
        self.badge.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.badge)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.title = label(title)
        self.hint = label(hint, "faint", wrap=True)
        v.addWidget(self.title)
        v.addWidget(self.hint)
        lay.addLayout(v, 1)
        self.btn = QPushButton(action)
        self.btn.setObjectName("primary")
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(self.btn)
        self.btn2 = None
        if action2:
            self.btn2 = QPushButton(action2)
            col.addWidget(self.btn2)
        lay.addLayout(col)
        self._state = None
        self.num = num

    def set_state(self, done: bool, current: bool):
        st = (done, current)
        if st == self._state:
            return
        self._state = st
        if done:
            self.badge.setPixmap(icons.pixmap("check", theme.OK_LED, 14))
            set_css(self.badge, f"background:{theme.OK_DK};border:1px solid {theme.OK_LED};"
                                f"border-radius:13px;")
            self.badge.setAccessibleName(f"{self.num}. adım tamam")
        else:
            self.badge.setPixmap(icons.pixmap("check", "transparent", 1))
            self.badge.setText(str(self.num))
            col = theme.ACCENT if current else theme.BORDER
            set_css(self.badge, f"border:1px solid {col};border-radius:13px;font-weight:700;"
                                f"color:{theme.TEXT if current else theme.TEXT_FAINT};")
            self.badge.setAccessibleName(f"{self.num}. adım" + (" (sıradaki)" if current else ""))
        set_css(self.title, f"color:{theme.TEXT_DIM if done else theme.TEXT};font-weight:600;")
        self.btn.setVisible(current and not done)
        if self.btn2:
            self.btn2.setVisible(current and not done)


class ControlPage(Page):
    teach_requested = Signal()
    model_changed = Signal(object)

    def __init__(self, ctx: Ctx, connect_cb):
        super().__init__(ctx)
        self.root.setContentsMargins(16, 14, 16, 14)
        self._connect_cb = connect_cb
        self._ghost_goal: Optional[list] = None
        self._path_warn = ""
        self._goal_moving_seen = False
        self._grip_sync = False                 # telemetriden kaydırıcı güncellenirken komut gönderme

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(14)
        split.setChildrenCollapsible(False)
        self.root.addWidget(split, 1)

        # ---- 3B
        vcard = Card("3B dijital ikiz")
        self.chk_ghost = QCheckBox("Hedefi önizle")
        self.chk_ghost.setChecked(True)
        self.chk_ghost.setToolTip("Hedef poz ve planlanan yol 3B görünümde gösterilir")
        vcard.add_header_widget(self.chk_ghost)
        self.viewer = Viewer3D(ctx.ctl.model)
        vcard.body.addWidget(self.viewer, 1)
        vcard.body.addWidget(label("Sol-sürükle: döndür  ·  tekerlek: yakınlaş  ·  sağ-sürükle: kaydır  ·  "
                                   "çift tık: sıfırla", "faint", wrap=True))
        split.addWidget(vcard)

        # ---- sağ sütun
        col = QWidget()
        col.setObjectName("page")
        cl = QVBoxLayout(col)
        cl.setContentsMargins(0, 0, 6, 0)
        cl.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(col)
        scroll.setMinimumWidth(480)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([860, 500])

        # hazırlık rehberi
        self.setup = Card("Hazırlık")
        self.steps = [
            SetupStep(1, "Bağlan", "Port seçip bağlanın (donanımsız deneme: MOCK).", "Bağlan"),
            SetupStep(2, "Motorları aç", "Sürücülere enerji verilir, eklemler tork tutar.", "Motorları aç"),
            SetupStep(3, "Home", "Kolu jog ile home pozuna getirin.",
                      "Kol home'da — referansı al", "Bulunduğu pozu home yap"),
        ]
        for st in self.steps:
            self.setup.body.addWidget(st)
        # Kart gizlenince alttaki kartlar yukarı zıplıyordu: yerine tek satırlık özet kalır.
        self.ready_line = label("", "oktext")
        self.ready_line.hide()
        self.steps[0].btn.clicked.connect(self._connect_cb)
        self.steps[1].btn.clicked.connect(lambda: self._set_enable(True))
        self.steps[2].btn.clicked.connect(self._at_home)
        self.steps[2].btn2.clicked.connect(self._set_home)
        cl.addWidget(self.setup)
        cl.addWidget(self.ready_line)

        # eksen ve referans işlemleri
        act = Card("Sürücü")
        self.btn_enable = QPushButton("Motorları aç")
        self.btn_enable.setIcon(icons.icon("power", theme.TEXT_DIM))
        self.btn_enable.clicked.connect(lambda: self._set_enable(not ctx.store.snapshot().enabled))
        self.btn_zero = QPushButton("Burayı home yap")
        self.btn_zero.setIcon(icons.icon("home", theme.TEXT_DIM))
        self.btn_zero.clicked.connect(self._set_home)
        self.btn_home = QPushButton("Home'a git")
        self.btn_home.setIcon(icons.icon("play", theme.TEXT_DIM))
        self.btn_home.clicked.connect(self._go_home)
        self.btn_teach = QPushButton("Programa ekle")
        self.btn_teach.setIcon(icons.icon("teach", theme.TEXT_DIM))
        self.btn_teach.setToolTip("Mevcut pozu Program sayfasındaki listeye MOVE_J adımı olarak ekler")
        self.btn_teach.clicked.connect(self.teach_requested)
        # Güç kesintisi sonrası: cihazın NVS'te sakladığı poz (fw0.7). Kol kaymadıysa tek tıkla referans.
        self.btn_last = QPushButton("Son poza referans al")
        self.btn_last.setIcon(icons.icon("home", theme.TEXT_DIM))
        self.btn_last.clicked.connect(self._zero_last)
        self.btn_last.hide()
        row1 = QHBoxLayout()
        row1.setSpacing(theme.SPACE_2)
        row1.addWidget(self.btn_enable, 1)
        row1.addWidget(self.btn_zero, 1)
        row2 = QHBoxLayout()
        row2.setSpacing(theme.SPACE_2)
        row2.addWidget(self.btn_home, 1)
        row2.addWidget(self.btn_teach, 1)
        act.body.addLayout(row1)
        act.body.addLayout(row2)
        act.body.addWidget(self.btn_last)
        cl.addWidget(act)

        # jog
        jog = Card("Jog")
        self.jog_frame = Segmented(["Eklem", "XYZ"], name="Jog çerçevesi")
        self.jog_frame.changed.connect(self._jog_frame_changed)
        jog.add_header_widget(self.jog_frame)
        self.jog_mode = Segmented(["Basılı tut", "0.1°", "1°", "5°"], name="Jog adımı")
        self.jog_mode.changed.connect(self._jog_mode_changed)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(theme.SPACE_2)
        mode_row.addWidget(label("ADIM", "h"))
        mode_row.addWidget(self.jog_mode)
        mode_row.addStretch(1)
        jog.body.addLayout(mode_row)
        jog.body.addWidget(hsep())
        self.rows = []
        for i, j in enumerate(JOINTS):
            row = JointRow(j)
            self.rows.append(row)
            for btn, d in ((row.minus, -1), (row.plus, +1)):
                btn.tick.connect(lambda i=i, d=d, b=btn: self._jog_tick(i, d, b))
                btn.released_hold.connect(ctx.ctl.jog_release)
                btn.step.connect(lambda i=i, d=d: self._jog_step(i, d))
            jog.body.addWidget(row)
        self.cart_rows = []
        for i, (k, n) in enumerate((("X", "İleri"), ("Y", "Sol"), ("Z", "Yukarı"))):
            row = CartRow(k, n)
            self.cart_rows.append(row)
            for btn, d in ((row.minus, -1), (row.plus, +1)):
                btn.tick.connect(lambda i=i, d=d, b=btn: self._xyz_tick(i, d, b))
                btn.released_hold.connect(ctx.ctl.jog_release)
                btn.step.connect(lambda i=i, d=d: self._xyz_step(i, d))
            row.hide()
            jog.body.addWidget(row)
        self.jog_hint = label("", "faint", wrap=True)
        jog.body.addWidget(self.jog_hint)
        cl.addWidget(jog)

        # J4 bilek servosu (fw0.12): yalnızca cihaz telemetride J4 bildirirse görünür
        self._j4_sync = False
        self.j4_card = Card("J4 · Bilek")
        self.j4_state = label("", "dim")
        self.j4_card.add_header_widget(self.j4_state)
        self.j4_slider = QSlider(Qt.Horizontal)
        self.j4_slider.setSingleStep(5)
        self.j4_slider.setPageStep(15)
        self.j4_slider.setAccessibleName("J4 bilek açısı (derece)")
        self.j4_slider.setToolTip("Bileği ön kol ekseni etrafında döndürür. Bırakınca gönderilir.")
        self.j4_slider.sliderReleased.connect(lambda: self._j4_move(self.j4_slider.value()))
        self.j4_slider.valueChanged.connect(self._j4_slider_changed)
        self.j4_value = label("", "dim")
        self.j4_value.setMinimumWidth(56)
        jrow = QHBoxLayout()
        jrow.setSpacing(theme.SPACE_2)
        self.j4_min_lbl, self.j4_max_lbl = label("", "h"), label("", "h")
        jrow.addWidget(self.j4_min_lbl)
        jrow.addWidget(self.j4_slider, 1)
        jrow.addWidget(self.j4_max_lbl)
        jrow.addWidget(self.j4_value)
        self.btn_j4_minus = JogButton("−", "Basılı tutun: J4 eksi yönde döner, bırakınca durur")
        self.btn_j4_plus = JogButton("+", "Basılı tutun: J4 artı yönde döner, bırakınca durur")
        for btn, d in ((self.btn_j4_minus, -1), (self.btn_j4_plus, +1)):
            btn.tick.connect(lambda d=d, b=btn: self._j4_tick(d, b))
            btn.released_hold.connect(ctx.ctl.j4_jog_release)
        self.btn_j4_zero = QPushButton("0°")
        self.btn_j4_zero.setToolTip("Bileği ortaya (0°) getirir")
        self.btn_j4_zero.clicked.connect(lambda: self._j4_move(0))
        self.btn_j4_off = QPushButton("Bırak")
        self.btn_j4_off.setToolTip("Servoya darbe kesilir: J4 tork vermez, elle çevrilebilir")
        self.btn_j4_off.clicked.connect(self._j4_off)
        jbrow = QHBoxLayout()
        jbrow.setSpacing(theme.SPACE_2)
        for w in (self.btn_j4_minus, self.btn_j4_zero, self.btn_j4_plus, self.btn_j4_off):
            jbrow.addWidget(w, 1)
        self.j4_card.body.addLayout(jrow)
        self.j4_card.body.addLayout(jbrow)
        self.j4_hint = label("", "faint", wrap=True)
        self.j4_card.body.addWidget(self.j4_hint)
        self._j4_set_range()
        self.j4_card.hide()
        cl.addWidget(self.j4_card)

        # gripper (fw0.11): yalnızca cihaz telemetride gripper bildirirse görünür
        self.grip_card = Card("Gripper")
        self.grip_state = label("", "dim")
        self.grip_card.add_header_widget(self.grip_state)
        self.grip_slider = QSlider(Qt.Horizontal)
        self.grip_slider.setRange(0, 100)
        self.grip_slider.setSingleStep(5)
        self.grip_slider.setPageStep(25)
        self.grip_slider.setAccessibleName("Gripper açıklığı (yüzde)")
        self.grip_slider.setToolTip("0 = kapalı, 100 = açık. Bırakınca gönderilir.")
        self.grip_slider.sliderReleased.connect(lambda: self._grip(self.grip_slider.value()))
        self.grip_slider.valueChanged.connect(self._grip_slider_changed)
        self.grip_value = label("", "dim")
        self.grip_value.setMinimumWidth(84)
        srow = QHBoxLayout()
        srow.setSpacing(theme.SPACE_2)
        srow.addWidget(label("KAPALI", "h"))
        srow.addWidget(self.grip_slider, 1)
        srow.addWidget(label("AÇIK", "h"))
        srow.addWidget(self.grip_value)
        self.btn_grip_open = QPushButton("Aç")
        self.btn_grip_open.clicked.connect(lambda: self._grip(100))
        # Tut: basılı tutuldukça yavaşça kapanır, nesneye değince bırakın: o açıklıkta durur ve tutar
        # (MG90S'de konum/akım geri bildirimi yok; sıkmayı durduran kullanıcının bırakmasıdır).
        self.btn_grip_touch = JogButton("Tut", "Basılı tutun: yavaşça kapanır. Nesneye değince bırakın, "
                                               "gripper o açıklıkta durup tutar (ezmez)")
        self.btn_grip_touch.tick.connect(self._grip_touch_tick)
        self.btn_grip_touch.released_hold.connect(self._grip_touch_release)
        self.btn_grip_close = QPushButton("Kapat")
        self.btn_grip_close.setToolTip("Tam kapatır (boşken). Nesne tutmak için Tut'u kullanın: tam kapanış nesneyi sıkar")
        self.btn_grip_close.clicked.connect(lambda: self._grip(0))
        self.btn_grip_off = QPushButton("Bırak")
        self.btn_grip_off.setToolTip("Servoya darbe kesilir: tork yok, elle açılabilir (tutulan nesne düşer)")
        self.btn_grip_off.clicked.connect(self._grip_off)
        brow = QHBoxLayout()
        brow.setSpacing(theme.SPACE_2)
        brow.addWidget(self.btn_grip_open, 1)
        brow.addWidget(self.btn_grip_touch, 1)
        brow.addWidget(self.btn_grip_close, 1)
        brow.addWidget(self.btn_grip_off, 1)
        self.grip_card.body.addLayout(srow)
        self.grip_card.body.addLayout(brow)
        self.grip_hint = label("", "faint", wrap=True)
        self.grip_card.body.addWidget(self.grip_hint)
        self.grip_card.hide()
        cl.addWidget(self.grip_card)

        # hedef sekmeleri
        mv = Card("Hedefe git")
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_joint_tab(), "Eklem hedefi")
        self.tabs.addTab(self._build_cart_tab(), "Kartezyen hedef")
        self.tabs.currentChanged.connect(lambda _: self._update_preview())
        mv.body.addWidget(self.tabs)
        # Etkisi soldaki 3B kartında olduğu için onay kutusu oraya taşındı.
        self.chk_ghost.toggled.connect(lambda _: self._update_preview())
        cl.addWidget(mv)
        cl.addStretch(1)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._update_preview)

    # ------------------------------------------------------------ hedef sekmeleri
    def _spin(self, lo, hi, dec, suffix, step):
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setDecimals(dec)
        sp.setSuffix(suffix)
        sp.setSingleStep(step)
        sp.setKeyboardTracking(False)
        sp.setMinimumWidth(120)
        sp.valueChanged.connect(lambda _: self._preview_timer.start())
        return sp

    def _build_joint_tab(self) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 10, 0, 0)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        self.spins = []
        for i, j in enumerate(JOINTS):
            g.addWidget(label(f"{j.key}  {j.name}", "dim"), i, 0)
            sp = self._spin(j.min_deg, j.max_deg, 1, " °", 1.0)
            self.spins.append(sp)
            g.addWidget(sp, i, 1)
            g.addWidget(label(f"{j.min_deg:+.0f}…{j.max_deg:+.0f}°", "faint"), i, 2)
        g.setColumnStretch(1, 1)
        b1 = QPushButton("Mevcut konumu al")
        b1.clicked.connect(self._copy_current)
        self.btn_go = QPushButton("Git")
        self.btn_go.setObjectName("primary")
        self.btn_go.setIcon(icons.icon("play", theme.TEXT))
        self.btn_go.clicked.connect(self._do_move)
        g.setColumnMinimumWidth(2, 110)
        g.addWidget(b1, N_JOINTS, 0, 1, 2)
        g.addWidget(self.btn_go, N_JOINTS, 2)
        self.lbl_move = label("", "faint", wrap=True)
        g.addWidget(self.lbl_move, N_JOINTS + 1, 0, 1, 3)
        return w

    def _build_cart_tab(self) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 10, 0, 0)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        m = self.ctx.ctl.model
        reach = m.max_reach() + abs(m.a1) + m.h1
        self.xyz = []
        for i, (ax, nm) in enumerate((("X", "ileri"), ("Y", "sol"), ("Z", "yukarı"))):
            g.addWidget(label(f"{ax}  ({nm}+)", "dim"), i, 0)
            sp = self._spin(-reach, reach, 0, " mm", 5.0)
            self.xyz.append(sp)
            g.addWidget(sp, i, 1, 1, 2)
        g.setColumnStretch(1, 1)
        g.addWidget(label("Dirsek", "dim"), 3, 0)
        self.elbow = QComboBox()
        self.elbow.addItems(["En yakın", "Yukarı", "Aşağı"])
        self.elbow.currentIndexChanged.connect(lambda _: self._preview_timer.start())
        g.addWidget(self.elbow, 3, 1, 1, 2)
        g.addWidget(label("Hareket", "dim"), 4, 0)
        self.motion = QComboBox()
        self.motion.addItems(["MoveJ · hızlı, yay çizer", "MoveL · düz çizgi"])
        self.motion.currentIndexChanged.connect(self._motion_changed)
        g.addWidget(self.motion, 4, 1, 1, 2)
        bt = QPushButton("Mevcut TCP'yi al")
        bt.clicked.connect(self._copy_tcp)
        self.btn_ik = QPushButton("Git")
        self.btn_ik.setObjectName("primary")
        self.btn_ik.setIcon(icons.icon("play", theme.TEXT))
        self.btn_ik.clicked.connect(self._do_ik)
        g.setColumnMinimumWidth(2, 110)
        g.addWidget(bt, 5, 0, 1, 2)
        g.addWidget(self.btn_ik, 5, 2)
        self.lbl_ik = label("", "faint", wrap=True)
        g.addWidget(self.lbl_ik, 6, 0, 1, 3)
        return w

    def _ik_mode(self) -> str:
        return {0: "nearest", 1: "up", 2: "down"}[self.elbow.currentIndex()]

    def _solve_ik(self):
        s = self.ctx.store.snapshot()
        return self.ctx.ctl.model.ik_solve([sp.value() for sp in self.xyz], s.angles, self._ik_mode())

    def _update_preview(self):
        if self._ghost_goal is not None:
            return                                  # hareket sürüyor: hedef ghost'u korunur
        ghost = None
        point = None
        path = None                                 # planlanan yol (eklem açıları)
        if self.chk_ghost.isChecked():
            if self.tabs.currentIndex() == 0:
                ghost = [sp.value() for sp in self.spins]
                path = self._joint_path(ghost)
            elif self.motion.currentIndex() == 1:
                p = self._plan_l()
                ghost = list(p.points[-1]) if p.ok else None
                point = ([sp.value() for sp in self.xyz], p.ok)
                path = np.asarray(p.points, float) if p.ok else None
                self._set_note(self.lbl_ik, f"Düz çizgi: {p.length:.0f} mm, ~{p.duration:.1f} sn" if p.ok
                               else f"⚠ {p.reason}", warn=not p.ok)
            else:
                r = self._solve_ik()
                ghost = r.solution
                point = ([sp.value() for sp in self.xyz], r.solution is not None)
                path = self._joint_path(r.solution) if r.solution else None
                self._set_note(self.lbl_ik, self._ik_text(r), warn=r.solution is None)
        self._show_path(path)
        self.viewer.set_ghost(ghost)
        if point is None:
            self.viewer.set_target_point(None)
        else:
            self.viewer.set_target_point(point[0], point[1])

    def _joint_path(self, target) -> Optional[np.ndarray]:
        """MoveJ yolu: eklem uzayında doğrusal ara pozlar (firmware de böyle gider)."""
        if target is None:
            return None
        a = np.asarray(self.ctx.store.snapshot().angles, float)
        b = np.asarray(target, float)
        if np.max(np.abs(b - a)) < 0.2:
            return None
        t = np.linspace(0.0, 1.0, 60)[:, None]
        return a + (b - a) * t

    def _show_path(self, points) -> None:
        """Yolu 3B'de şerit olarak çiz; yasak bölgeye giren noktaları kırmızı işaretle."""
        if points is None or not len(points):
            self.viewer.set_path(None)
            self._path_warn = ""
            return
        m = self.ctx.ctl.model
        pts = np.asarray(points, float)
        tcp = m.fk_many(pts)[1]
        hit = check_path(m, pts, m.obstacles, stride=max(1, len(pts) // 80))
        self._path_warn = "" if hit is None else hit[1]
        self.viewer.set_path(tcp, tcp[hit[0]][None, :] if hit is not None else None)

    @staticmethod
    def _set_note(lbl, text: str, warn: bool = False):
        """Bilgi/uyarı satırı: renk satır içi span yerine tema rolünden gelir."""
        if lbl.text() != text:
            lbl.setText(text)
        set_role(lbl, "warntext" if warn else "faint")

    def _ik_text(self, r) -> str:
        if r.solution is None:
            return f"⚠ {r.reason}"
        e = {"up": "dirsek yukarı", "down": "dirsek aşağı"}.get(r.elbow, "")
        return "Çözüm: " + "   ".join(f"{j.key} {a:+.1f}°" for j, a in zip(JOINTS, r.solution)) + f"   ({e})"

    def _copy_current(self):
        for sp, a in zip(self.spins, self.ctx.store.snapshot().angles):
            sp.setValue(a)

    def _copy_tcp(self):
        t = self.ctx.ctl.model.tcp(self.ctx.store.snapshot().angles)
        for sp, val in zip(self.xyz, t):
            sp.setValue(round(float(val)))

    def _go(self, targets):
        if self.ctx.report(self.ctx.ctl.move_j(targets), "MoveJ gönderildi"):
            self._track_goal(list(targets))

    def _track_goal(self, targets):
        self._ghost_goal = targets
        self._goal_moving_seen = False
        self.viewer.set_ghost(targets if self.chk_ghost.isChecked() else None)

    def _do_move(self):
        self._go([sp.value() for sp in self.spins])

    def _motion_changed(self, idx: int):
        self.elbow.setEnabled(idx == 0)             # MoveL mevcut dirsek duruşunu korur
        self._preview_timer.start()

    def _plan_l(self):
        return self.ctx.ctl.validator.check_move_l(self.ctx.store.snapshot(), [sp.value() for sp in self.xyz])

    def _do_ik(self):
        if self.motion.currentIndex() == 1:
            p = self._plan_l()
            if self.ctx.report(self.ctx.ctl.move_l([sp.value() for sp in self.xyz]), "MoveL gönderildi") and p.ok:
                self._track_goal(list(p.points[-1]))
            return
        r = self._solve_ik()
        self._set_note(self.lbl_ik, self._ik_text(r), warn=r.solution is None)
        if r.solution is None:
            self.ctx.notify("warn", f"IK: {r.reason}")
            return
        self._go(r.solution)

    # ------------------------------------------------------------ jog / sürücü
    # ------------------------------------------------------------ J4
    def _j4_set_range(self):
        mn, mx = self.ctx.ctl.j4_limits
        if (self.j4_slider.minimum(), self.j4_slider.maximum()) != (round(mn), round(mx)):
            self._j4_sync = True
            try:
                self.j4_slider.setRange(round(mn), round(mx))
            finally:
                self._j4_sync = False
            self.j4_min_lbl.setText(f"{mn:.0f}°")
            self.j4_max_lbl.setText(f"{mx:.0f}°")
            self._j4_slider_changed_text()

    def _j4_move(self, deg: float):
        self.ctx.report(self.ctx.ctl.j4_move(float(deg)))

    def _j4_tick(self, d: int, btn):
        r = self.ctx.ctl.j4_jog(d)
        if not r.ok:
            self.ctx.notify("warn", f"J4 jog engellendi: {r.reason}")
            btn.force_release()

    def _j4_slider_changed_text(self):
        self.j4_value.setText(f"{self.j4_slider.value()}°")

    def _j4_slider_changed(self, value: int):
        self._j4_slider_changed_text()
        if not self._j4_sync and not self.j4_slider.isSliderDown():
            self._j4_move(value)                   # klavye / tıklama ile adım: hemen gönder

    def _j4_off(self):
        if not self.ctx.confirm("J4 bırakılsın mı?", "Servoya darbe kesilir. Bilek gripper'ın ağırlığıyla "
                                "dönebilir.", ok="Bırak", danger=True):
            return
        self.ctx.report(self.ctx.ctl.j4_release(), "J4 bırakıldı")

    def _refresh_j4(self, s, busy: bool):
        show = s.connected and s.has_j4
        self.j4_card.setVisible(show)
        if not show:
            return
        self._j4_set_range()
        ok = self.ctx.ctl.validator.check_j4(s).ok and not busy
        for w in (self.j4_slider, self.btn_j4_zero):
            w.setEnabled(ok)
        for b in (self.btn_j4_minus, self.btn_j4_plus):
            b.setEnabled(ok and s.j4 is not None)                         # konum bilinmeli
        self.btn_j4_off.setEnabled(s.j4_state in ("H", "M") and not busy)    # kilitliyken de
        text = {"R": "serbest", "M": "dönüyor", "H": "tutuyor"}.get(s.j4_state, "")
        self.j4_state.setText(f"{s.j4:.1f}° · {text}" if s.j4 is not None else text)
        if s.j4 is not None and not self.j4_slider.isSliderDown() and s.j4_state == "H" \
                and self.j4_slider.value() != round(s.j4):
            self._j4_sync = True                   # jog ya da konsol değiştirdi: kaydırıcı izlesin
            try:
                self.j4_slider.setValue(round(s.j4))
            finally:
                self._j4_sync = False
        if busy:
            hint = "Program çalışıyor."
        elif s.latched:
            hint = "Kilitli alarm: J4 bulunduğu açıda tutuyor. Bırak ile serbest kalır."
        elif s.j4_state == "R":
            hint = "Serbest: ilk komutta servo hedefe kendi hızıyla gider. Önce 0° ile ortalayın."
        else:
            hint = "Motorlar kapalıyken de çalışır (servo ayrı beslenir). STOP ve E-STOP J4'ü yerinde tutar."
        self._set_note(self.j4_hint, hint, warn=bool(s.latched))

    # ------------------------------------------------------------ gripper
    def _grip(self, pct: float):
        self.ctx.report(self.ctx.ctl.gripper(float(pct)))

    def _grip_touch_tick(self):
        r = self.ctx.ctl.gripper_touch()
        if not r.ok:
            self.btn_grip_touch.force_release()
            self.ctx.report(r)

    def _grip_touch_release(self):
        self.ctx.ctl.gripper_hold()

    def _grip_deg(self, pct: float) -> float:
        c, o = self.ctx.ctl.grip_cal
        return grip_us_to_deg(c + (o - c) * pct / 100.0)

    def _grip_slider_changed_text(self):
        v = self.grip_slider.value()
        self.grip_value.setText(f"%{v} · {self._grip_deg(v):.0f}°")

    def _grip_slider_changed(self, value: int):
        self._grip_slider_changed_text()
        if not self._grip_sync and not self.grip_slider.isSliderDown():
            self._grip(value)                      # klavye / tıklama ile adım: hemen gönder

    def _grip_off(self):
        s = self.ctx.store.snapshot()
        if s.grip_state == "H" and not self.ctx.confirm(
                "Gripper bırakılsın mı?", "Servoya darbe kesilir. Gripper bir nesne tutuyorsa nesne düşer.",
                ok="Bırak", danger=True):
            return
        self.ctx.report(self.ctx.ctl.gripper_release(), "Gripper bırakıldı")

    def _jog_mode_changed(self, idx: int):
        for r in self.rows + self.cart_rows:
            r.set_hold_mode(STEP_SIZES[idx] is None)

    def _jog_frame_changed(self, idx: int):
        self.release_all()
        for r in self.rows:
            r.setVisible(idx == 0)
        for r in self.cart_rows:
            r.setVisible(idx == 1)
        for i, (a, b) in enumerate(zip(STEP_SIZES, XYZ_STEPS)):
            if a is not None:
                self.jog_mode.group.button(i).setText(f"{a:g}°" if idx == 0 else f"{b:g} mm")

    def _xyz_tick(self, i: int, d: int, btn):
        res = self.ctx.ctl.jog_xyz(i, d)
        if not res.ok:
            self.ctx.notify("warn", f"XYZ jog durdu: {res.reason}")
            btn.force_release()

    def _xyz_step(self, i: int, d: int):
        p = self.ctx.ctl.model.tcp(self.ctx.store.snapshot().angles)
        p[i] += d * XYZ_STEPS[self.jog_mode.index()]
        self.ctx.report(self.ctx.ctl.move_l(p))

    def _jog_tick(self, i: int, d: int, btn):
        res = self.ctx.ctl.jog(i, d)
        if not res.ok:
            self.ctx.notify("warn", f"Jog engellendi: {res.reason}")
            btn.force_release()

    def _jog_step(self, i: int, d: int):
        s = self.ctx.store.snapshot()
        if not s.homed:
            self.ctx.notify("warn", "Adım jog referans ister: önce 'Basılı tut' moduyla homing yapın")
            return
        j = JOINTS[i]
        tgt = list(s.angles)
        tgt[i] = max(j.min_deg, min(j.max_deg, tgt[i] + d * STEP_SIZES[self.jog_mode.index()]))
        self.ctx.report(self.ctx.ctl.move_j(tgt))

    @property
    def driving(self) -> bool:
        """Herhangi bir jog düğmesi basılı mı (dead-man akıyor mu)."""
        return (any(r.driving for r in self.rows + self.cart_rows)
                or self.btn_j4_minus.holding or self.btn_j4_plus.holding)

    def release_all(self):
        self.btn_grip_touch.force_release()
        self.btn_j4_minus.force_release()
        self.btn_j4_plus.force_release()
        for r in self.rows + self.cart_rows:
            r.minus.force_release()
            r.plus.force_release()

    def _set_enable(self, on: bool):
        s = self.ctx.store.snapshot()
        if not on and s.homed and not self.ctx.confirm(
                "Motorları kapat", "Motorlar kapanınca eklemler tork tutmaz ve kol kayabilir.\n"
                "Enkoder olmadığı için referans silinir; yeniden almanız gerekir.\n\nKapatılsın mı?",
                "Kapat", danger=True):
            return
        self.ctx.report(self.ctx.ctl.set_enable(on))

    @staticmethod
    def _pose_text(pose) -> str:
        return "  ".join(f"{j.key} {a:+.1f}°" for j, a in zip(JOINTS, pose))

    def _at_home(self):
        """Kol fiziksel olarak kayıtlı home pozunda: referansı oradan al."""
        home = tuple(self.ctx.ctl.model.home)
        if self.ctx.report(self.ctx.ctl.zero(home), f"Referans alındı: kol home'da ({self._pose_text(home)})"):
            self._set_targets(home)

    def _set_home(self):
        """Ekrandaki pozu home olarak kaydet; referans yoksa aynı anda referansı da al."""
        s, ctl = self.ctx.store.snapshot(), self.ctx.ctl
        pose = tuple(round(a, 3) for a in s.angles)
        res = ctl.validator.check_zero(s, pose) if s.homed else ctl.zero(pose)
        if not self.ctx.report(res, f"Home kaydedildi: {self._pose_text(pose)}"):
            return
        self._set_targets(pose)
        model = replace(ctl.model, home=pose)
        try:
            save_model(model)
        except OSError as e:
            self.ctx.notify("error", f"Home dosyaya kaydedilemedi, yalnızca bu oturumda geçerli: {e}")
        self.model_changed.emit(model)

    def _zero_last(self):
        """Cihazda saklı son poza referans al: kol enerji kesilirken neredeyse oradaydı."""
        pose = self.ctx.store.snapshot().last_pose
        if pose is None:
            return
        if self.ctx.report(self.ctx.ctl.zero_last(), f"Referans alındı: {self._pose_text(pose)}"):
            self._set_targets(pose)

    def _set_targets(self, pose):
        for sp, a in zip(self.spins, pose):                 # hedef gölgesi eski pozda kalmasın
            sp.setValue(a)

    def _go_home(self):
        self._go(list(self.ctx.ctl.model.home))

    # ------------------------------------------------------------ yenileme
    def on_shown(self, visible: bool):
        self.viewer.set_active(visible)
        if not visible:
            self.release_all()

    def set_model(self, model):
        self.viewer.set_model(model)
        self._update_preview()

    def refresh(self, s):
        v = self.ctx.ctl.validator
        busy = self.ctx.ctl.runner.active
        # rehber
        done = [s.connected, s.connected and s.enabled, s.connected and s.homed]
        cur = next((i for i, d in enumerate(done) if not d), None)
        self.setup.setVisible(cur is not None)
        self.ready_line.setVisible(cur is None)
        if cur is None:
            self.ready_line.setText("✓ Hazır: bağlı · motorlar açık · referans alındı")
        for i, st in enumerate(self.steps):
            st.set_state(done[i], i == cur)
        self.steps[0].btn.setEnabled(not s.connected)
        self.steps[1].btn.setEnabled(v.check_enable(s, True).ok)
        zero_ok = v.check_zero(s).ok
        self.steps[2].btn.setEnabled(zero_ok)
        self.steps[2].btn2.setEnabled(zero_ok)
        upright = all(abs(a) < 0.05 for a in self.ctx.ctl.model.home)
        self.steps[2].hint.setText("Home: " + ("dik duruş" if upright else self._pose_text(self.ctx.ctl.model.home))
                                   + ". Kolu jog ile getirin.")

        # jog
        hold = self.jog_mode.index() == 0
        for i, row in enumerate(self.rows):
            row.set_angle(s.angles[i] if s.connected else None, s.homed,
                          self._ghost_goal[i] if self._ghost_goal else None)
            if busy:
                okm = okp = False
            elif hold:
                okm, okp = v.check_jog(s, i, -1).ok, v.check_jog(s, i, +1).ok
            else:
                base = v.check_move(s, s.angles).ok
                okm = okp = base
            row.minus.setEnabled(okm)
            row.plus.setEnabled(okp)
        xyz = self.jog_frame.index() == 1
        sing = self.ctx.ctl.model.singularity(s.angles) if s.homed else ""
        if xyz:
            ready = s.fsm != "MOVING" and not s.loading if hold else not s.moving
            ok = (not busy and s.connected and s.homed and s.enabled and not s.latched and not s.tlm_stale
                  and ready and not sing)
            tcp = self.ctx.ctl.model.tcp(s.angles) if s.connected else (None,) * 3
            for row, val in zip(self.cart_rows, tcp):
                row.set_value(val)
                row.minus.setEnabled(ok)
                row.plus.setEnabled(ok)
        if busy:
            hint = "Program çalışıyor: manuel hareket kapalı."
        elif not s.connected:
            hint = "Bağlantı yok."
        elif not s.enabled:
            hint = "Jog için motorları açın."
        elif not s.homed:
            hint = "XYZ jog için önce home alın." if xyz else "Referans yok: limit ve zemin koruması kapalı. Yavaş hızda, dikkatle sürün."
        elif xyz and sing:
            hint = sing + "."
        else:
            hint = "Bırakınca durur. Limit ve zemin koruması etkin."
        if self.driving:                        # dead-man geri bildirimi: komut aktığı görünsün
            hint = "Sürülüyor — bırakınca durur."
        self._set_note(self.jog_hint, hint,
                       warn=s.connected and s.enabled and (not s.homed or (xyz and sing)))

        # sürücü
        self.btn_enable.setText("Motorları kapat" if s.enabled else "Motorları aç")
        set_role(self.btn_enable, "" if s.enabled else "primary")
        self.btn_enable.setEnabled(v.check_enable(s, not s.enabled).ok and not busy)
        self.btn_zero.setEnabled(s.homed and zero_ok and not busy)      # referans yokken rehberdeki düğmeler kullanılır
        home = self.ctx.ctl.model.home
        at_home = s.homed and all(abs(a - b) <= ARRIVE_TOL_DEG for a, b in zip(s.angles, home))
        self.btn_home.setEnabled(not busy and not at_home and v.check_move(s, home).ok)
        self.btn_home.setText("Home'da" if at_home else "Home'a git")
        self.btn_home.setToolTip(f"Kayıtlı home: {self._pose_text(home)}")
        self.btn_teach.setEnabled(s.connected and s.homed and not s.tlm_stale)
        show_last = bool(s.last_pose) and not s.homed and s.connected
        self.btn_last.setVisible(show_last)
        if show_last:
            self.btn_last.setEnabled(zero_ok and not busy)
            warn = "" if s.last_clean else "  (enerji hareket sırasında kesilmiş: kol kaymış olabilir)"
            self.btn_last.setToolTip(f"Cihazdaki son poz: {self._pose_text(s.last_pose)}{warn}")
            self.btn_last.setText(f"Son poza referans al:  {self._pose_text(s.last_pose)}")

        # hedef
        chk = v.check_move(s, [sp.value() for sp in self.spins])
        self.btn_go.setEnabled(chk.ok and not busy)
        warn = getattr(self, "_path_warn", "")
        if not chk.ok:
            self._set_note(self.lbl_move, f"⚠ {chk.reason}", warn=True)
        elif warn:
            self._set_note(self.lbl_move, f"⚠ Yol çarpışıyor: {warn}", warn=True)
        else:
            self._set_note(self.lbl_move, "")
        base = v.check_move(s, s.angles)
        self.btn_ik.setEnabled(base.ok and not busy)

        if self._ghost_goal is not None:
            if s.fsm == "MOVING":
                self._goal_moving_seen = True
            arrived = s.fsm == "READY" and all(abs(a - b) <= ARRIVE_TOL_DEG
                                               for a, b in zip(s.angles, self._ghost_goal))
            ended = self._goal_moving_seen and s.fsm != "MOVING"        # vardı veya STOP ile kesildi
            if arrived or ended or s.latched or not s.connected:
                self._ghost_goal = None
                self._update_preview()

        self._refresh_j4(s, busy)
        self._refresh_gripper(s, busy)
        self.viewer.set_tool(s.j4, s.gripper)
        self.viewer.set_angles(s.angles, s.connected, s.homed)

    def _refresh_gripper(self, s, busy: bool):
        show = s.connected and s.has_gripper
        self.grip_card.setVisible(show)
        if not show:
            return
        ok = self.ctx.ctl.validator.check_gripper(s).ok and not busy
        for w in (self.grip_slider, self.btn_grip_close, self.btn_grip_open):
            w.setEnabled(ok)
        self.btn_grip_touch.setEnabled(ok and s.gripper is not None)        # konum bilinmeli (serbest değil)
        self.btn_grip_off.setEnabled(s.grip_state in ("H", "M") and not busy)    # kilitliyken de
        pos = s.gripper
        text = {"R": "serbest", "M": "hareket ediyor", "H": "tutuyor"}.get(s.grip_state, "")
        self.grip_state.setText(f"%{pos:.0f} · {self._grip_deg(pos):.0f}° · {text}" if pos is not None else text)
        if pos is not None and not self.grip_slider.isSliderDown() and s.grip_state == "H" \
                and self.grip_slider.value() != round(pos):
            self._grip_sync = True                 # program ya da konsol değiştirdi: kaydırıcı izlesin
            try:
                self.grip_slider.setValue(round(pos))
            finally:
                self._grip_sync = False
        if not self.grip_value.text():
            self._grip_slider_changed_text()
        if busy:
            hint = "Program çalışıyor: gripper programdan sürülüyor."
        elif s.latched:
            hint = "Kilitli alarm: gripper bulunduğu yerde tutuyor. Bırak ile serbest kalır."
        elif s.grip_state == "R":
            hint = "Serbest: ilk komutta servo hedefe kendi hızıyla gider. Tut için önce Aç."
        else:
            hint = ("Nesne tutmak için Tut'u basılı tutun, değince bırakın: o açıklıkta durur, sıkmaz. "
                    "STOP ve E-STOP gripper'ı yerinde dondurur, nesne düşmez.")
        self._set_note(self.grip_hint, hint, warn=bool(s.latched))

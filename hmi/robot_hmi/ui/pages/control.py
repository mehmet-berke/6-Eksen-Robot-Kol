"""Kontrol sayfası: 3B ikiz + hazırlık rehberi + jog + MoveJ / Kartezyen hedef."""
from __future__ import annotations

import time
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy, QSplitter, QTabWidget, QVBoxLayout, QWidget)

import numpy as np

from ...collision import check_path
from ...config import JOINTS, N_JOINTS, Joint, grip_us_to_deg
from ...kinematics import save_model
from ...program import ARRIVE_TOL_DEG
from .. import addons, icons, motion, theme
from ..fit import ColumnFit
from ..pick_tab import PickTab
from ..viewer3d import Viewer3D
from ..widgets import Card, CartRow, JogButton, JointRow, Segmented, label, set_css, set_role
from .base import Ctx, Page

STEP_SIZES = (None, 0.1, 1.0, 5.0)           # derece
GRIP_BTN_H = 48                              # gripper düğmeleri: dördü aynı boy
XYZ_STEPS = (None, 1.0, 5.0, 20.0)           # mm
AUTO_HINT = "Otomatik mod: jog ve elle hareket kapalı. Home'a git serbest; elle sürmek için üst bardan Manuel'e geçin."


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
        self.root.setContentsMargins(theme.SPACE_2, theme.SPACE_2, theme.SPACE_2, theme.SPACE_1)
        self._density = None                   # "normal" / "compact": pencere yüksekliğine göre
        self._connect_cb = connect_cb
        self._ghost_goal: Optional[list] = None
        self._path_warn = ""
        self._goal_moving_seen = False

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(4)
        split.setChildrenCollapsible(False)
        self.root.addWidget(split, 1)

        # ---- 3B
        vcard = Card("3B dijital ikiz")
        self.chk_ghost = addons.ToggleSwitch("Hedefi önizle")
        self.chk_ghost.setChecked(True)
        self.chk_ghost.setToolTip("Hedef poz ve planlanan yol 3B görünümde gösterilir")
        vcard.add_header_widget(self.chk_ghost)
        self.viewer = Viewer3D(ctx.ctl.model)
        self.viewer.setMinimumHeight(150)          # kısa ekranda Hedefe git ve Gripper altına sığsın
        vcard.body.addWidget(self.viewer, 1)
        self.viewer_hint = label("Sol-sürükle: döndür  ·  tekerlek: yakınlaş  ·  sağ-sürükle: kaydır  ·  "
                                 "çift tık: sıfırla", "faint", wrap=True)
        vcard.body.addWidget(self.viewer_hint)
        # kilitli alarm / E-STOP: 3B kartının kenarı kırmızı nabız atar (ikiz "donmuş" görünmesin)
        self.alarm_glow = motion.BorderGlow(vcard, theme.ALARM, inset=theme.SHADOW, width=2.5)
        # Sol sütun: 3B görünüm + altında Hedefe git. Sağ sütun böylece kaydırmadan sığar.
        left = QWidget()
        left.setObjectName("page")
        self.left_col = QVBoxLayout(left)
        self.left_col.setContentsMargins(0, 0, 0, 0)
        self.left_col.setSpacing(0)
        self.left_col.addWidget(vcard, 1)
        split.addWidget(left)

        # ---- sağ sütun
        col = QWidget()
        col.setObjectName("page")
        cl = QVBoxLayout(col)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        # Yalnız beklenmedik küçük pencerede devreye giren yedek: normal ekranlarda çubuk görünmez.
        scroll = self.right_scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(col)
        scroll.setMinimumWidth(500)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([880, 500])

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
        # Yalnız sıradaki adım görünür (kart sağ sütunda Gripper'ın altına sığsın); ilerleme başlıkta.
        self.setup_progress = label("", "dim")
        # adım bitince başlıkta tik çizilir; sıradaki adım kayarak gelir (v1.13)
        self.setup_tick = motion.TickBadge(18)
        self.setup_tick.hide()
        self.setup.add_header_widget(self.setup_tick)
        self.setup.add_header_widget(self.setup_progress)
        self._setup_cur = -1
        # Kart gizlenince alttaki kartlar yukarı zıplıyordu: yerine tek satırlık özet kalır.
        self.ready_line = label("", "oktext")
        self.ready_line.hide()
        self.steps[0].btn.clicked.connect(self._connect_cb)
        self.steps[1].btn.clicked.connect(lambda: self._set_enable(True))
        self.steps[2].btn.clicked.connect(self._at_home)
        self.steps[2].btn2.clicked.connect(self._set_home)

        # eksen ve referans işlemleri
        act = self.act_card = Card("Sürücü")
        act.add_header_widget(self.ready_line)           # hazır özeti başlıkta: ayrı satır kaplamaz
        self.btn_enable = QPushButton("Motorları aç")
        self.btn_enable.clicked.connect(lambda: self._set_enable(not ctx.store.snapshot().enabled))
        self.btn_zero = QPushButton("Burayı home yap")
        self.btn_zero.clicked.connect(self._set_home)
        self.btn_upright = QPushButton("Kolu düz yap")
        self.btn_upright.setToolTip("Kolu elle dimdik getirdin: ekran dik gösterir, referans buradan alınır. "
                                    "Motorlar kapalıysa açılır (kol yerinde tutulur, hareket etmez).")
        self.btn_upright.clicked.connect(self._upright)
        self.btn_home = QPushButton("Home'a git")
        self.btn_home.setIcon(icons.icon("play", theme.TEXT_DIM))
        self.btn_home.clicked.connect(self._go_home)
        self.ring_home = motion.RingOverlay(self.btn_home)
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
        row1.addWidget(self.btn_upright, 1)
        row2 = QHBoxLayout()
        row2.setSpacing(theme.SPACE_2)
        row2.addWidget(self.btn_home, 1)
        row2.addWidget(self.btn_teach, 1)
        act.body.addLayout(row1)
        act.body.addLayout(row2)
        act.body.addWidget(self.btn_last)
        cl.addWidget(act)
        cl.addSpacing(theme.SPACE_1)

        # jog
        jog = self.jog_card = Card("Jog")
        # Adım seçimi ve çerçeve başlık satırında: kart bir satır kısalır.
        self.jog_mode = Segmented(["Basılı tut", "0.1°", "1°", "5°"], name="Jog adımı")
        self.jog_mode.setToolTip("Jog adımı: basılı tutunca sürekli, ya da her tıklamada sabit açı")
        self.jog_mode.changed.connect(self._jog_mode_changed)
        jog.add_header_widget(self.jog_mode)
        self.jog_frame = Segmented(["Eklem", "XYZ"], name="Jog çerçevesi")
        self.jog_frame.changed.connect(self._jog_frame_changed)
        jog.add_header_widget(self.jog_frame)
        jog.body.setSpacing(theme.SPACE_1)
        self.rows = []
        for i, j in enumerate(JOINTS):
            row = JointRow(j)
            self.rows.append(row)
            for btn, d in ((row.minus, -1), (row.plus, +1)):
                btn.tick.connect(lambda i=i, d=d, b=btn: self._jog_tick(i, d, b))
                btn.released_hold.connect(ctx.ctl.jog_release)
                btn.step.connect(lambda i=i, d=d: self._jog_step(i, d))
            jog.body.addWidget(row)
        # J4 bilek servosu (fw0.12): J1–J3 gibi bir jog satırı. Hep görünür (yer değişmesin); cihaz J4
        # bildirmezse ya da bağlı değilken düğmeleri pasiftir ve durum satırı nedenini yazar.
        # Servo mutlak konumlu: referans gerekmez, motorlar kapalıyken de döner (ayrı beslenir).
        mn, mx = ctx.ctl.j4_limits
        self._j4_last_step = None              # (hedef, zaman): adım modunda art arda tıklama
        self.j4_row = JointRow(Joint("J4", "Bilek", float(mn), float(mx), 60.0, 120.0))
        for btn, d in ((self.j4_row.minus, -1), (self.j4_row.plus, +1)):
            btn.tick.connect(lambda d=d, b=btn: self._j4_tick(d, b))
            btn.released_hold.connect(ctx.ctl.j4_jog_release)
            btn.step.connect(lambda d=d: self._j4_step(d))
        jog.body.addWidget(self.j4_row)
        self.j4_bar = QWidget()
        jb = QHBoxLayout(self.j4_bar)
        jb.setContentsMargins(0, 0, 0, 0)
        jb.setSpacing(theme.SPACE_2)
        self.j4_state = label("", "dim", wrap=True)
        jb.addWidget(self.j4_state, 1)
        self.btn_j4_zero = QPushButton("J4 0°")
        self.btn_j4_zero.setToolTip("Bileği ortaya (0°) getirir")
        self.btn_j4_zero.clicked.connect(self._j4_zero)
        self.btn_j4_off = QPushButton("J4 bırak")
        self.btn_j4_off.setToolTip("Servoya darbe kesilir: J4 tork vermez, elle çevrilebilir")
        self.btn_j4_off.clicked.connect(self._j4_off)
        for b in (self.btn_j4_zero, self.btn_j4_off):
            b.setMinimumWidth(88)
            jb.addWidget(b)
        jog.body.addWidget(self.j4_bar)
        # Bilek modülü J5 (eğilme) ve J6 (dönme), fw0.16: J4 gibi satırlar. Yalnız cihaz J5/J6 bildirince
        # görünür (eski profillerde düzen değişmez). Her ikisi de uç noktasını (TCP) hareket ettirir.
        self.wr_rows = {}
        self._wr_last_step = {5: None, 6: None}
        for jn, name in ((5, "Bilek eğ."), (6, "Bilek dön.")):
            mn, mx = ctx.ctl.wrist_limits(jn)
            row = JointRow(Joint(f"J{jn}", name, float(mn), float(mx), 60.0, 120.0))
            for btn, d in ((row.minus, -1), (row.plus, +1)):
                btn.tick.connect(lambda jn=jn, d=d, b=btn: self._wr_tick(jn, d, b))
                btn.released_hold.connect(lambda jn=jn: ctx.ctl.wrist_jog_release(jn))
                btn.step.connect(lambda jn=jn, d=d: self._wr_step(jn, d))
            row.setVisible(False)
            self.wr_rows[jn] = row
            jog.body.addWidget(row)
        self.wr_bar = QWidget()
        wb = QHBoxLayout(self.wr_bar)
        wb.setContentsMargins(0, 0, 0, 0)
        wb.setSpacing(theme.SPACE_2)
        self.wr_state = label("", "dim", wrap=True)
        wb.addWidget(self.wr_state, 1)
        self.btn_wr_zero = QPushButton("J5 J6 0°")
        self.btn_wr_zero.setToolTip("Bilek modülünü düz konuma (J5 = J6 = 0°) getirir")
        self.btn_wr_zero.clicked.connect(self._wr_zero)
        self.btn_wr_off = QPushButton("J5 J6 bırak")
        self.btn_wr_off.setToolTip("J5 ve J6 servolarına darbe kesilir: tork vermez, elle çevrilebilir")
        self.btn_wr_off.clicked.connect(self._wr_off)
        for b in (self.btn_wr_zero, self.btn_wr_off):
            b.setMinimumWidth(88)
            wb.addWidget(b)
        self.wr_bar.setVisible(False)
        jog.body.addWidget(self.wr_bar)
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
        cl.addSpacing(theme.SPACE_1)

        # gripper (fw0.11): hep görünür; cihaz telemetride gripper bildirmezse düğmeler pasif.
        # Dört düğme aynı boyda, tek ızgarada: Aç · Tut · Kapat · Bırak.
        self.grip_card = Card("Gripper")
        self.grip_state = label("", "dim")
        self.grip_card.add_header_widget(self.grip_state)
        # açıklık halkası (v1.12): yay yeni açıklığa akarak döner; tutarken yeşil
        self.grip_ring = addons.ProgressRing(size=20, stroke=3)
        self.grip_ring.setRange(0, 100)
        self.grip_ring.setToolTip("Gripper açıklığı (%0 kapalı, %100 açık)")
        self.grip_ring.setAccessibleName("Gripper açıklığı")
        self.grip_card.add_header_widget(self.grip_ring)
        self.btn_grip_open = QPushButton("Aç")
        self.btn_grip_open.setToolTip("Tam açar")
        self.btn_grip_open.clicked.connect(lambda: self._grip(100))
        self.btn_grip_touch = JogButton("Tut", "Basılı tutun: yavaşça kapanır. Nesneye değince bırakın, "
                                               "gripper o açıklıkta durup tutar (ezmez)")
        # Jog düğmesi stili (sabit kare boy) yerine diğer üçüyle aynı düğme; basılıyken yine vurgulanır.
        self.btn_grip_touch.setObjectName("grip")
        set_css(self.btn_grip_touch, f'QPushButton[driving="true"] {{ background:{theme.ACCENT};'
                                     f' color:{theme.TEXT_ON_ACCENT}; border-color:{theme.ACCENT_HI}; }}')
        self.btn_grip_touch.tick.connect(self._grip_touch_tick)
        self.btn_grip_touch.released_hold.connect(self._grip_touch_release)
        self.btn_grip_close = QPushButton("Kapat")
        self.btn_grip_close.setToolTip("Tam kapatır (boşken). Nesne tutmak için Tut'u kullanın: tam kapanış nesneyi sıkar")
        self.btn_grip_close.clicked.connect(lambda: self._grip(0))
        self.btn_grip_off = QPushButton("Bırak")
        self.btn_grip_off.setToolTip("Servoya darbe kesilir: tork yok, elle açılabilir (tutulan nesne düşer)")
        self.btn_grip_off.clicked.connect(self._grip_off)
        grid = QGridLayout()
        grid.setSpacing(theme.SPACE_2)
        self.grip_buttons = (self.btn_grip_open, self.btn_grip_touch, self.btn_grip_close, self.btn_grip_off)
        for col, b in enumerate(self.grip_buttons):
            b.setFixedHeight(GRIP_BTN_H)
            b.setMinimumWidth(0)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            grid.addWidget(b, 0, col)
            grid.setColumnStretch(col, 1)
        self.grip_card.body.addLayout(grid)
        self.grip_hint = label("", "faint", wrap=True)
        self.grip_card.body.addWidget(self.grip_hint)
        cl.addWidget(self.grip_card)
        # Hazırlık rehberi sağ sütunun en altında (Gripper'ın altı); her şey hazır olunca gizlenir.
        cl.addWidget(self.setup)
        self.right_col = cl

        # hedef sekmeleri
        mv = self.mv_card = Card("Hedefe git")
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_joint_tab(), "Eklem hedefi")
        self.tabs.addTab(self._build_cart_tab(), "Kartezyen hedef")
        self.pick = PickTab(ctx, self.viewer)                       # bitirme fikir 3: nesneyi otomatik al
        self.pick_index = self.tabs.addTab(self.pick, "Nesne al")
        self.tabs.currentChanged.connect(lambda _: self._update_preview())
        mv.body.addWidget(self.tabs)
        # Etkisi soldaki 3B kartında olduğu için onay kutusu oraya taşındı.
        self.chk_ghost.toggled.connect(lambda _: self._update_preview())
        self.left_col.addWidget(mv)
        cl.addStretch(1)
        # Kısa ekranda sağ sütun yine taşarsa önce Hazırlık rehberi (geçici kart), hâlâ sığmazsa Gripper
        # sola, Hedefe git'in altına geçer. Sıra önemli: ilk kurulan denetim önce çalışır.
        self.setup_fit = ColumnFit(scroll, self.setup, cl, lambda: cl.count() - 1, self.left_col)
        self.grip_fit = ColumnFit(scroll, self.grip_card, cl,
                                  lambda: cl.indexOf(self.setup) if self.setup_fit.is_home else cl.count() - 1,
                                  self.left_col, first=self.setup_fit)
        self._fit_sig = None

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
        sp.setMinimumWidth(96)
        sp.valueChanged.connect(lambda _: self._preview_timer.start())
        return sp

    @staticmethod
    def _target_grid(w: QWidget) -> QGridLayout:
        g = QGridLayout(w)
        g.setContentsMargins(0, theme.SPACE_2, 0, 0)
        g.setHorizontalSpacing(theme.SPACE_3)
        g.setVerticalSpacing(theme.SPACE_1)
        return g

    def _build_joint_tab(self) -> QWidget:
        # Yatay: etiketler üstte, kutular altta, düğmeler sağda. 3B görünümün altına sığar.
        w = QWidget()
        g = self._target_grid(w)
        self.spins = []
        for i, j in enumerate(JOINTS):
            cap = label(f"{j.key}  {j.name}", "dim")
            cap.setToolTip(f"Aralık {j.min_deg:+.0f}…{j.max_deg:+.0f}°")
            g.addWidget(cap, 0, i)
            sp = self._spin(j.min_deg, j.max_deg, 1, " °", 1.0)
            sp.setToolTip(cap.toolTip())
            self.spins.append(sp)
            g.addWidget(sp, 1, i)
            g.setColumnStretch(i, 1)
        b1 = QPushButton("Mevcut konumu al")
        b1.clicked.connect(self._copy_current)
        self.btn_go = QPushButton("Git")
        self.btn_go.setObjectName("primary")
        self.btn_go.setIcon(icons.icon("play", theme.TEXT))
        self.btn_go.setMinimumWidth(96)
        self.btn_go.clicked.connect(self._do_move)
        self.ring_go = motion.RingOverlay(self.btn_go)
        g.addWidget(b1, 1, N_JOINTS)
        g.addWidget(self.btn_go, 1, N_JOINTS + 1)
        self.lbl_move = label("", "faint", wrap=True)
        g.addWidget(self.lbl_move, 2, 0, 1, N_JOINTS + 2)
        return w

    def _build_cart_tab(self) -> QWidget:
        w = QWidget()
        g = self._target_grid(w)
        m = self.ctx.ctl.model
        reach = m.max_reach() + abs(m.a1) + m.h1
        self.xyz = []
        for i, (ax, nm) in enumerate((("X", "ileri"), ("Y", "sol"), ("Z", "yukarı"))):
            g.addWidget(label(f"{ax}  ({nm}+)", "dim"), 0, i)
            sp = self._spin(-reach, reach, 0, " mm", 5.0)
            self.xyz.append(sp)
            g.addWidget(sp, 1, i)
            g.setColumnStretch(i, 1)
        g.addWidget(label("Dirsek", "dim"), 0, 3)
        self.elbow = QComboBox()
        self.elbow.addItems(["En yakın", "Yukarı", "Aşağı"])
        self.elbow.currentIndexChanged.connect(lambda _: self._preview_timer.start())
        g.addWidget(self.elbow, 1, 3)
        g.addWidget(label("Hareket", "dim"), 0, 4)
        self.motion = QComboBox()
        self.motion.addItems(["MoveJ · hızlı, yay çizer", "MoveL · düz çizgi"])
        self.motion.currentIndexChanged.connect(self._motion_changed)
        g.addWidget(self.motion, 1, 4)
        bt = QPushButton("Mevcut TCP'yi al")
        bt.clicked.connect(self._copy_tcp)
        self.btn_ik = QPushButton("Git")
        self.btn_ik.setObjectName("primary")
        self.btn_ik.setIcon(icons.icon("play", theme.TEXT))
        self.btn_ik.setMinimumWidth(96)
        self.btn_ik.clicked.connect(self._do_ik)
        self.ring_ik = motion.RingOverlay(self.btn_ik)
        g.addWidget(bt, 1, 5)
        g.addWidget(self.btn_ik, 1, 6)
        self.lbl_ik = label("", "faint", wrap=True)
        g.addWidget(self.lbl_ik, 2, 0, 1, 7)
        return w

    def _ik_mode(self) -> str:
        return {0: "nearest", 1: "up", 2: "down"}[self.elbow.currentIndex()]

    def _solve_ik(self):
        s = self.ctx.store.snapshot()
        return self.ctx.ctl.model.ik_solve([sp.value() for sp in self.xyz], s.angles, self._ik_mode())

    def _update_preview(self):
        if self._ghost_goal is not None:
            return                                  # hareket sürüyor: hedef ghost'u korunur
        on_pick = self.tabs.currentIndex() == self.pick_index
        if on_pick != self.pick._active:
            if not on_pick:
                self.viewer.set_target_point(None)
            self.pick.set_active(on_pick)
        if on_pick:
            return                                  # nesne, hedef ve gölgeyi Nesne al sekmesi çizer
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
        if lbl.property("compact_hidden"):      # sıkı düzende yalnız uyarılar yer kaplar
            lbl.setVisible(bool(warn) and bool(text))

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

    def _go(self, targets, ring=None):
        if self.ctx.report(self.ctx.ctl.move_j(targets), "MoveJ gönderildi"):
            self._track_goal(list(targets), ring)

    def _track_goal(self, targets, ring=None):
        self._ghost_goal = targets
        self._goal_moving_seen = False
        # ilerleme halkası: başlangıçtan hedefe kalan en büyük eklem farkı (v1.13)
        if getattr(self, "_goal_ring", None) is not None and self._goal_ring is not ring:
            self._goal_ring.hide()
        self._goal_ring = ring
        self._goal_from = list(self.ctx.store.snapshot().angles)
        if ring is not None:
            ring.set_fraction(0.0)
        self.viewer.set_ghost(targets if self.chk_ghost.isChecked() else None)

    def _do_move(self):
        self._go([sp.value() for sp in self.spins], self.ring_go)

    def _motion_changed(self, idx: int):
        self.elbow.setEnabled(idx == 0)             # MoveL mevcut dirsek duruşunu korur
        self._preview_timer.start()

    def _plan_l(self):
        return self.ctx.ctl.validator.check_move_l(self.ctx.store.snapshot(), [sp.value() for sp in self.xyz])

    def _do_ik(self):
        if self.motion.currentIndex() == 1:
            p = self._plan_l()
            if self.ctx.report(self.ctx.ctl.move_l([sp.value() for sp in self.xyz]), "MoveL gönderildi") and p.ok:
                self._track_goal(list(p.points[-1]), self.ring_ik)
            return
        r = self._solve_ik()
        self._set_note(self.lbl_ik, self._ik_text(r), warn=r.solution is None)
        if r.solution is None:
            self.ctx.notify("warn", f"IK: {r.reason}")
            return
        self._go(r.solution, self.ring_ik)

    # ------------------------------------------------------------ jog / sürücü
    # ------------------------------------------------------------ J4
    def _j4_move(self, deg: float):
        self.ctx.report(self.ctx.ctl.j4_move(float(deg)))

    def _j4_zero(self):
        self._j4_last_step = None
        self._j4_move(0)

    def _j4_tick(self, d: int, btn):
        r = self.ctx.ctl.j4_jog(d)
        if not r.ok:
            self.ctx.notify("warn", f"J4 jog engellendi: {r.reason}")
            btn.force_release()

    def _j4_step(self, d: int):
        """Adım modu: J4'ü seçili adım kadar döndür (sınırda durur)."""
        s = self.ctx.store.snapshot()
        if s.j4 is None:
            self.ctx.notify("warn", "J4 serbest: önce bir açıya gönderin (ör. J4 0°)")
            return
        mn, mx = self.ctx.ctl.j4_limits
        step = STEP_SIZES[self.jog_mode.index()] or 0.0
        # Art arda tıklamalar telemetriyi beklemeden birikir: son hedef taze ise ondan devam et.
        now = time.monotonic()
        last = self._j4_last_step
        base = last[0] if last is not None and now - last[1] < 1.0 else s.j4
        goal = round(max(mn, min(mx, base + d * step)), 1)
        self._j4_last_step = (goal, now)
        self._j4_move(goal)

    def _j4_off(self):
        self._j4_last_step = None
        if not self.ctx.confirm("J4 bırakılsın mı?", "Servoya darbe kesilir. Bilek gripper'ın ağırlığıyla "
                                "dönebilir.", "Bırak"):
            return
        self.ctx.report(self.ctx.ctl.j4_release(), "J4 bırakıldı")

    # ------------------------------------------------------------ J5 / J6 (bilek modülü)
    def _wr_tick(self, jn: int, d: int, btn):
        r = self.ctx.ctl.wrist_jog(jn, d)
        if not r.ok:
            self.ctx.notify("warn", f"J{jn} jog engellendi: {r.reason}")
            btn.force_release()

    def _wr_step(self, jn: int, d: int):
        s = self.ctx.store.snapshot()
        if s.wrist_angle(jn) is None:
            self.ctx.notify("warn", f"J{jn} serbest: önce bir açıya gönderin (ör. J5 J6 0°)")
            return
        mn, mx = self.ctx.ctl.wrist_limits(jn)
        step = STEP_SIZES[self.jog_mode.index()] or 0.0
        now = time.monotonic()
        last = self._wr_last_step[jn]
        base = last[0] if last is not None and now - last[1] < 1.0 else s.wrist_angle(jn)
        goal = round(max(mn, min(mx, base + d * step)), 1)
        self._wr_last_step[jn] = (goal, now)
        self.ctx.report(self.ctx.ctl.wrist_move(jn, goal))

    def _wr_zero(self):
        self._wr_last_step = {5: None, 6: None}
        for jn in (5, 6):
            r = self.ctx.ctl.wrist_move(jn, 0.0)
            if not r.ok:
                return self.ctx.report(r)

    def _wr_off(self):
        self._wr_last_step = {5: None, 6: None}
        if not self.ctx.confirm("J5 ve J6 bırakılsın mı?", "Servolara darbe kesilir. Bilek gripper'ın "
                                "ağırlığıyla eğilebilir.", "Bırak"):
            return
        for jn in (5, 6):
            r = self.ctx.ctl.wrist_release(jn)
            if not r.ok:
                return self.ctx.report(r)
        self.ctx.notify("ok", "J5 ve J6 bırakıldı")

    def _refresh_wrist56(self, s, busy: bool):
        show = self.jog_frame.index() == 0 and s.connected and s.has_j56
        for row in self.wr_rows.values():
            row.setVisible(show)
        self.wr_bar.setVisible(show)
        if not show:
            return
        ok_any = False
        for jn, row in self.wr_rows.items():
            mn, mx = self.ctx.ctl.wrist_limits(jn)
            row.set_range(float(mn), float(mx))
            a = s.wrist_angle(jn)
            text = {"R": "serbest", "M": "dönüyor", "H": "tutuyor"}.get(s.wrist_state(jn), "")
            row.set_angle(a, a is not None, note="" if a is not None else text)
            ok = self.ctx.ctl.validator.check_wrist(s, jn).ok and not busy
            ok_any |= ok
            for b in (row.minus, row.plus):
                b.setEnabled(ok and a is not None)
        self.btn_wr_zero.setEnabled(ok_any)
        self.btn_wr_off.setEnabled(not busy and any(s.wrist_state(j) in ("H", "M") for j in (5, 6)))
        if busy:
            state = "Program çalışıyor."
        elif s.latched and "R" in (s.j5_state, s.j6_state):
            state = "Kilitli alarm: CLEAR FAULT gerekir. Serbest eklem tutmuyor."
        elif s.latched:
            state = "Kilitli alarm: J5/J6 bulundukları açıda tutuyor."
        elif "R" in (s.j5_state, s.j6_state):
            state = "Serbest: önce J5 J6 0° ile açı verin."
        else:
            state = "J5 ve J6 ucu (TCP) hareket ettirir; zemin payı denetlenir."
        self.wr_state.setToolTip(state)
        self._set_note(self.wr_state, state, warn=bool(s.latched))

    def _refresh_j4(self, s, busy: bool):
        joint = self.jog_frame.index() == 0                 # XYZ çerçevesinde J4 satırı yok
        self.j4_row.setVisible(joint)
        self.j4_bar.setVisible(joint)
        if not joint:
            return
        if not (s.connected and s.has_j4):
            for b in (self.j4_row.minus, self.j4_row.plus, self.btn_j4_zero, self.btn_j4_off):
                b.setEnabled(False)
            self.j4_row.set_angle(None, False)
            short = "Bağlantı yok." if not s.connected else "Bu firmware J4 sürmüyor."
            self.j4_state.setToolTip("" if not s.connected else
                                     "Ayarlar > Firmware yükleme'den \"Bilek ve gripper\" profilini yükleyin.")
            self._set_note(self.j4_state, short)
            return
        mn, mx = self.ctx.ctl.j4_limits
        self.j4_row.set_range(float(mn), float(mx))
        text = {"R": "serbest", "M": "dönüyor", "H": "tutuyor"}.get(s.j4_state, "")
        self.j4_row.set_angle(s.j4, s.j4 is not None, note="" if s.j4 is not None else text)
        ok = self.ctx.ctl.validator.check_j4(s).ok and not busy
        self.btn_j4_zero.setEnabled(ok)
        for b in (self.j4_row.minus, self.j4_row.plus):
            b.setEnabled(ok and s.j4 is not None)                         # konum bilinmeli
        self.btn_j4_off.setEnabled(s.j4_state in ("H", "M") and not busy)    # kilitliyken de
        if busy:
            state = "Program çalışıyor: J4 programdan sürülüyor."
        elif s.latched and s.j4_state == "R":
            state = "Kilitli alarm: CLEAR FAULT gerekir. J4 serbest, tutmuyor."
        elif s.latched:
            state = "Kilitli alarm: J4 bulunduğu açıda tutuyor. J4 bırak ile serbest kalır."
        elif s.j4_state == "R":
            state = "J4 serbest: önce J4 0° ile bir açıya gönderin."
        else:
            state = f"J4 {text} · motorlar kapalıyken de döner, STOP ve E-STOP yerinde tutar."
        short = state
        if self._density == "compact":            # kısa ekranda tek satır; tamamı ipucunda
            short = ("Programdan sürülüyor" if busy else "Kilitli alarm: CLEAR FAULT" if s.latched and s.j4_state == "R"
                     else "Kilitli alarm: J4 tutuyor" if s.latched
                     else "Önce J4 0° ile açı verin" if s.j4_state == "R" else f"J4 {text}")
        self.j4_state.setToolTip(state)
        self._set_note(self.j4_state, short, warn=bool(s.latched))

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

    def _grip_off(self):
        s = self.ctx.store.snapshot()
        if s.grip_state == "H" and not self.ctx.confirm(
                "Gripper bırakılsın mı?", "Servoya darbe kesilir. Gripper bir nesne tutuyorsa nesne düşer.",
                ok="Bırak", danger=True):
            return
        self.ctx.report(self.ctx.ctl.gripper_release(), "Gripper bırakıldı")

    def _jog_mode_changed(self, idx: int):
        for r in self.rows + self.cart_rows + [self.j4_row, *self.wr_rows.values()]:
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
        return any(r.driving for r in self.rows + self.cart_rows + [self.j4_row, *self.wr_rows.values()])

    def release_all(self):
        self.btn_grip_touch.force_release()
        for r in self.rows + self.cart_rows + [self.j4_row, *self.wr_rows.values()]:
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
        if not self.ctx.require_engineer("home pozunu değiştirmek"):
            return
        s, ctl = self.ctx.store.snapshot(), self.ctx.ctl
        pose = tuple(round(a, 3) for a in s.angles)
        if s.homed and not self.ctx.confirm(
                "Burayı home yap", f"Kayıtlı home pozu {self._pose_text(pose)} olacak. Önceki home kaybolur ve "
                "\"Home'a git\" bundan sonra buraya gider. Devam?", "Home yap"):
            return
        res = ctl.validator.check_zero(s, pose) if s.homed else ctl.zero(pose)
        if not self.ctx.report(res, f"Home kaydedildi: {self._pose_text(pose)}"):
            return
        self._set_targets(pose)
        model = replace(ctl.model, home=pose)
        try:
            save_model(model, source="Kontrol: burayı home yap")
        except OSError as e:
            self.ctx.notify("error", f"Home dosyaya kaydedilemedi, yalnızca bu oturumda geçerli: {e}")
        self.model_changed.emit(model)

    def _upright(self):
        """Kolu düz yap: kol elle dik getirildi; ekran koşulsuz dik çizer, referans buradan alınır."""
        ctl = self.ctx.ctl
        pose = ctl.upright_pose()
        if self.ctx.store.snapshot().homed and not self.ctx.confirm(
                "Kolu düz yap", "Kol şu an referanslı. Devam ederseniz kol elle dimdik getirilmiş sayılır ve "
                "referans buradan yeniden alınır; kol gerçekten dik değilse konum yanlış olur. Devam?",
                "Referansı yeniden al", danger=True):
            return
        if self.ctx.report(ctl.zero_upright(), "Kol dik kabul edildi, referans alındı"):
            self._set_targets(pose)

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
        """Güvenli konuma dönüş: Otomatik modda da serbest (elle hareketin tek istisnası)."""
        home = list(self.ctx.ctl.model.home)
        if self.ctx.report(self.ctx.ctl.go_home(), "Home'a gidiliyor"):
            self._track_goal(home, self.ring_home)

    def _lock_manual(self, s):
        """Otomatik mod: J4–J6 ve gripper elle sürülmez (bırakma düğmeleri serbest kalır)."""
        for b in (self.j4_row.minus, self.j4_row.plus, self.btn_j4_zero):
            b.setEnabled(False)
        for row in getattr(self, "wr_rows", {}).values():          # J5/J6 (fw0.16)
            row.minus.setEnabled(False)
            row.plus.setEnabled(False)
        if hasattr(self, "btn_wr_zero"):
            self.btn_wr_zero.setEnabled(False)
        for b in self.grip_buttons:
            if b is not getattr(self, "btn_grip_off", None):
                b.setEnabled(False)
        if self.j4_row.isVisible() and s.connected and s.has_j4:
            self.j4_state.setToolTip(AUTO_HINT)
            self._set_note(self.j4_state, "Otomatik mod: J4 elle sürülmez.")
        if s.connected and s.has_gripper:
            self.grip_hint.setToolTip(AUTO_HINT)
            self._set_note(self.grip_hint, "Otomatik mod: gripper programdan sürülür.")

    def _setup_anim(self, cur):
        """Rehberde adım ilerleyince başlıkta tik çizilir, yeni adım sağdan kayarak gelir."""
        prev, self._setup_cur = self._setup_cur, (len(self.steps) if cur is None else cur)
        if prev < 0 or self._setup_cur == prev:
            return
        if self._setup_cur > prev:
            self.setup_tick.show()
            self.setup_tick.play()
            if cur is not None:
                QTimer.singleShot(0, lambda w=self.steps[cur]: motion.slide_in_widget(w))
        else:
            self.setup_tick.reset()
            self.setup_tick.hide()

    def goal_fraction(self, angles) -> float:
        """Hedefe ne kadar yaklaşıldı (0..1): başlangıçtaki en büyük eklem farkına göre."""
        goal, start = self._ghost_goal, getattr(self, "_goal_from", None)
        if not goal or not start:
            return 0.0
        d0 = max(abs(a - b) for a, b in zip(start, goal))
        if d0 < 1e-6:
            return 1.0
        d = max(abs(a - b) for a, b in zip(angles, goal))
        return max(0.0, min(1.0, 1.0 - d / d0))

    # ------------------------------------------------------------ yenileme
    def on_shown(self, visible: bool):
        self.viewer.set_active(visible)
        if not visible:
            self.release_all()
            self.pick.set_active(False)
        else:
            self._update_preview()

    def set_model(self, model):
        self.viewer.set_model(model)
        self._update_preview()
        if self.pick._active:
            self.pick.replan()                      # yeni boylar/limitlerle yeniden planla

    # ------------------------------------------------------------ yoğunluk
    COMPACT_BELOW = 860        # sayfa yüksekliği (px): altında sıkı düzen

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._apply_density()

    def _apply_density(self):
        """Kısa pencerede (1366x768, %125/%150 ölçek) sağ sütunu kaydırmadan sığdırır:
        jog düğmeleri ve satırlar küçülür, ipuçları ipucu balonuna geçer."""
        mode = "compact" if self.height() < self.COMPACT_BELOW else "normal"
        if mode == self._density:
            return
        self._density = mode
        compact = mode == "compact"
        for row in (*self.rows, self.j4_row, *self.wr_rows.values(), *self.cart_rows):
            row.set_compact(compact)
        for w in (self.jog_hint, self.grip_hint, self.viewer_hint):
            w.setProperty("compact_hidden", compact)
            w.setVisible(not compact and bool(w.text()))
        for b in self.grip_buttons:
            b.setFixedHeight(theme.HIT_MIN + 8 if compact else GRIP_BTN_H)
        self.grip_fit.schedule()
        self.setup_fit.schedule()

    def _schedule_fit(self):
        sig = (self.setup.isVisibleTo(self), self.j4_row.isVisibleTo(self), self.grip_card.isVisibleTo(self),
               self.jog_hint.isVisibleTo(self), self.j4_bar.isVisibleTo(self), self.wr_bar.isVisibleTo(self),
               self._density,
               tuple(st.isVisibleTo(self) for st in self.steps), self.mv_card.isVisibleTo(self))
        if sig != self._fit_sig:
            self._fit_sig = sig
            self.grip_fit.schedule()
            self.setup_fit.schedule()

    def refresh(self, s):
        v = self.ctx.ctl.validator
        busy = self.ctx.ctl.runner.active
        auto = self.ctx.ctl.auto                 # Otomatik mod: elle kumanda kilitli, Home'a git serbest
        lock = busy or auto
        # rehber
        done = [s.connected, s.connected and s.enabled, s.connected and s.homed]
        cur = next((i for i, d in enumerate(done) if not d), None)
        self.setup.setVisible(cur is not None)
        # Referans/motor yokken ya da kilitli alarmda Hedefe git zaten kullanılamaz:
        # kısa ekranda yerini 3B'ye bırakır.
        self.mv_card.setVisible(self._density != "compact" or (cur is None and not s.latched))
        self.ready_line.setVisible(cur is None and not s.latched)   # alarmda "Hazır" yazmaz
        if cur is None:
            self.ready_line.setText("✓ Hazır: bağlı · motorlar açık · referans var")
        for i, st in enumerate(self.steps):
            st.set_state(done[i], i == cur)
            st.setVisible(i == cur)                     # yalnız sıradaki adım: kart sağ sütuna sığar
            st.hint.setVisible(i == cur)
        if cur is not None:
            self.setup_progress.setText(f"adım {cur + 1}/{len(self.steps)}")
        self._setup_anim(cur)
        self.steps[0].btn.setEnabled(not s.connected and not getattr(self.ctx.window, "_busy_link", False))
        self.steps[1].btn.setEnabled(v.check_enable(s, True).ok)
        zero_ok = v.check_zero(s).ok and not auto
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
            if lock:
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
            ok = (not lock and s.connected and s.homed and s.enabled and not s.latched and not s.tlm_stale
                  and ready and not sing)
            tcp = self.ctx.ctl.model.tcp(s.angles) if s.connected else (None,) * 3
            for row, val in zip(self.cart_rows, tcp):
                row.set_value(val)
                row.minus.setEnabled(ok)
                row.plus.setEnabled(ok)
        if busy:
            hint = "Program çalışıyor: manuel hareket kapalı."
        elif auto:
            hint = AUTO_HINT
        elif not s.connected:
            hint = "Bağlantı yok."
        elif s.latched:
            hint = "Kilitli alarm: sebebi giderip CLEAR FAULT'a basın."
        elif not s.enabled:
            hint = "Jog için motorları açın."
        elif not s.homed:
            hint = "XYZ jog için önce home alın." if xyz else "Referans yok: limit ve zemin koruması kapalı. Yavaş hızda, dikkatle sürün."
        elif xyz and sing:
            hint = sing + "."
        else:
            hint = "Bırakınca durur. Limit ve zemin koruması etkin."
        if self.driving:                        # dead-man geri bildirimi: komut aktığı görünsün
            hint = self.ctx.ctl.speed_note or "Sürülüyor — bırakınca durur."
        self._set_note(self.jog_hint, hint,
                       warn=s.connected and (s.latched or (s.enabled and (not s.homed or (xyz and sing)))))

        # sürücü
        self.btn_enable.setText("Motorları kapat" if s.enabled else "Motorları aç")
        set_role(self.btn_enable, "" if s.enabled else "primary")
        self.btn_enable.setEnabled(v.check_enable(s, not s.enabled).ok and not busy)
        self.btn_zero.setEnabled(s.homed and zero_ok and not lock)      # referans yokken rehberdeki düğmeler kullanılır
        self.btn_upright.setEnabled(v._link(s).ok and not s.moving and not lock)   # motorlar kapalıyken de
        home = self.ctx.ctl.model.home
        at_home = s.homed and all(abs(a - b) <= ARRIVE_TOL_DEG for a, b in zip(s.angles, home))
        self.btn_home.setEnabled(not busy and not at_home and v.check_move(s, home).ok)
        self.btn_home.setText("Home'da" if at_home else "Home'a git")
        self.btn_home.setToolTip(f"Kayıtlı home: {self._pose_text(home)}")
        self.btn_teach.setEnabled(s.connected and s.homed and not s.tlm_stale and not lock)
        show_last = bool(s.last_pose) and not s.homed and s.connected
        self.btn_last.setVisible(show_last)
        if show_last:
            self.btn_last.setEnabled(zero_ok and not lock)
            warn = "" if s.last_clean else "  (enerji hareket sırasında kesilmiş: kol kaymış olabilir)"
            self.btn_last.setToolTip(f"Cihazdaki son poz: {self._pose_text(s.last_pose)}{warn}")
            self.btn_last.setText(f"Son poza referans al:  {self._pose_text(s.last_pose)}")

        # hedef
        chk = v.check_move(s, [sp.value() for sp in self.spins])
        self.btn_go.setEnabled(chk.ok and not lock)
        warn = getattr(self, "_path_warn", "")
        if not chk.ok:
            self._set_note(self.lbl_move, f"⚠ {chk.reason}", warn=True)
        elif warn:
            self._set_note(self.lbl_move, f"⚠ Yol çarpışıyor: {warn}", warn=True)
        else:
            self._set_note(self.lbl_move, "")
        base = v.check_move(s, s.angles)
        self.btn_ik.setEnabled(base.ok and not lock)

        if self._ghost_goal is not None:
            if s.fsm == "MOVING":
                self._goal_moving_seen = True
            arrived = s.fsm == "READY" and all(abs(a - b) <= ARRIVE_TOL_DEG
                                               for a, b in zip(s.angles, self._ghost_goal))
            ended = self._goal_moving_seen and s.fsm != "MOVING"        # vardı veya STOP ile kesildi
            ring = getattr(self, "_goal_ring", None)
            if ring is not None:
                ring.set_fraction(self.goal_fraction(s.angles))
            if arrived or ended or s.latched or not s.connected:
                if ring is not None:
                    if arrived:
                        ring.finish()
                    else:
                        ring.hide()
                    self._goal_ring = None
                self._ghost_goal = None
                self._update_preview()
        if s.connected and s.latched:
            self.alarm_glow.pulse(theme.ALARM)
        elif self.alarm_glow.pulsing:
            self.alarm_glow.stop()

        self.pick.refresh(s)
        self._refresh_j4(s, busy)
        self._refresh_wrist56(s, busy)
        self._refresh_gripper(s, busy)
        if auto and not busy:
            self._lock_manual(s)
        self._schedule_fit()
        self.viewer.set_tool(s.j4, s.gripper, s.j5, s.j6)
        self.viewer.set_angles(s.angles, s.connected, s.homed)

    def _set_ring(self, pos, state: str):
        ring = self.grip_ring
        on = pos is not None
        if ring.isEnabled() != on:
            ring.setEnabled(on)
        val = int(round(pos)) if on else 0
        if ring.value() != val:
            ring.setValue(val)
        ring.set_holding(state == "H")

    def _refresh_gripper(self, s, busy: bool):
        if not (s.connected and s.has_gripper):
            for b in self.grip_buttons:
                b.setEnabled(False)
            if not s.connected:
                self.grip_state.setText("bağlı değil")
                hint = "Bağlantı yok."
            else:
                self.grip_state.setText("yok")
                hint = "Bu firmware gripper sürmüyor."
            self.grip_hint.setToolTip("" if not s.connected else
                                      "Ayarlar > Firmware yükleme'den \"Bilek ve gripper\" profilini yükleyin.")
            self._set_note(self.grip_hint, hint)
            self._set_ring(None, "")
            return
        self.grip_hint.setToolTip("")
        ok = self.ctx.ctl.validator.check_gripper(s).ok and not busy
        for w in (self.btn_grip_close, self.btn_grip_open):
            w.setEnabled(ok)
        self.btn_grip_touch.setEnabled(ok and s.gripper is not None)        # konum bilinmeli (serbest değil)
        self.btn_grip_off.setEnabled(s.grip_state in ("H", "M") and not busy)    # kilitliyken de
        pos = s.gripper
        text = {"R": "serbest", "M": "hareket ediyor", "H": "tutuyor"}.get(s.grip_state, "")
        self.grip_state.setText(f"%{pos:.0f} · {self._grip_deg(pos):.0f}° · {text}" if pos is not None else text)
        self._set_ring(pos, s.grip_state)
        if busy:
            hint = "Program çalışıyor: gripper programdan sürülüyor."
        elif s.latched and s.grip_state == "R":
            hint = "Kilitli alarm: CLEAR FAULT gerekir. Gripper serbest, tutmuyor."
        elif s.latched:
            hint = "Kilitli alarm: gripper bulunduğu yerde tutuyor. Bırak ile serbest kalır."
        elif s.grip_state == "R":
            hint = "Serbest: ilk komutta servo hedefe kendi hızıyla gider. Tut için önce Aç."
        else:
            hint = ("Nesne tutmak için Tut'u basılı tutun, değince bırakın: o açıklıkta durur, sıkmaz. "
                    "STOP ve E-STOP gripper'ı yerinde dondurur, nesne düşmez.")
        self._set_note(self.grip_hint, hint, warn=bool(s.latched))

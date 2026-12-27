"""Ayarlar sayfası: soldaki menüde beş kategori (Robot · Takım / Gripper · Hareket ve limitler · Sistem ·
Dosyalar). Kinematik model (şema doğrulamalı, atomik kayıt), hareket, sürücü bilgisi, firmware yükleme,
güncellemeler, dosya konumları."""
from __future__ import annotations

import os
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout,
                               QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)
from PySide6.QtWidgets import QButtonGroup, QFileDialog, QSizePolicy, QStackedWidget

from ...config import (ACC_RISE_S, VERSION, BLEND_MAX_FRAC, GEAR_RATIO, GRIPPER_CLOSED_DEG, GRIPPER_OPEN_DEG,
                       GRIPPER_SLOW_PCT_S, GRIPPER_SLOW_ZONE_PCT, GRIPPER_SPEED_PCT_S, grip_deg_to_us,
                       HB_PERIOD_S, HB_TIMEOUT_S,
                       J4_CENTER_MAX, J4_CENTER_MIN, J4_MAX_DEG, J4_MAX_VEL_DEG_S, J4_MIN_DEG,
                       J4_US_CENTER_DEFAULT, J4_US_PER_DEG, JOG_TTL_MS, JOINTS, LINEAR_MAX_MM_S, MANUAL_TCP_MAX_MM_S, STEPS_PER_DEG, TLM_PERIOD_MS, data_dir)
from ... import backup
from ...kinematics import (KinematicModel, change_log_path, config_integrity, save_model,
                           user_config_path)
from ...updater import CHANNELS, DEFAULT_CHANNEL, RELEASES_PAGE
from ...workspace import section as workspace_section
from .. import addons, icons, motion, theme
from ..firmware_card import FirmwareCard
from ..widgets import Card, label, set_role
from .base import Ctx, Page

# Kategoriler (rapor 14.2 #6): anahtar, menü adı, alt yazı. Kartlar kategorisinin sayfasında, içerik boyunda.
CATEGORIES = (("robot", "Robot", "Kinematik, tahrik"),
              ("tool", "Takım / Gripper", "Gripper, J4 bilek"),
              ("motion", "Hareket ve limitler", "MoveJ, S-curve, blend"),
              ("system", "Sistem", "Firmware, güncelleme"),
              ("files", "Dosyalar", "Yedek, klasörler"))

FIELDS = (("h1", "Taban → omuz (J2) yüksekliği", 1, 2000),
          ("a1", "Omuz yatay ofseti", -1000, 1000),
          ("lateral", "Yanal ofset (kol düzlemi, + sol)", -300, 300),
          ("l2", "Üst kol J2 → J3", 1, 2000),
          ("l3", "Ön kol J3 → J4 servo üstü", 1, 2000),
          ("floor_z", "Zemin yüksekliği", -2000, 2000),
          ("clearance", "Zemin güvenlik payı", 0, 500))


MODEL_BUSY_TIP = "Program çalışıyor: kinematik ayarı değiştirmek için önce programı durdurun."


class _Masonry:
    """Kartları içerik boylarıyla sütunlara dağıtır (her kart en kısa sütuna). Sütun sayısı
    görünen genişliğe ve kartların en küçük genişliğine göre 1–3: geniş ekranda sayfa kaydırmadan
    sığar, dar ekranda ya da yüksek Windows ölçeğinde kartlar sağdan kesilmez.

    Genişlik kaydırma alanının görünen kısmından okunur. Eskiden içerik genişliğinden okunuyordu;
    içerik taşınca genişlik büyüyor, sütun sayısı düşmüyordu (%125'te 366 px kesik)."""
    COL_MIN = 430

    def __init__(self, host: QWidget, view: Optional[QScrollArea] = None):
        self.host = host
        self.view = view
        self.row = QHBoxLayout(host)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(theme.SPACE_2)
        self.cards: list = []
        self.cols: list = []
        self._n = 0
        self._sig = None
        host.installEventFilter(_ResizeHook(host, self.relayout))
        if view is not None:
            view.viewport().installEventFilter(_ResizeHook(view, self.relayout))

    def add(self, card: QWidget):
        self.cards.append(card)
        self.relayout(force=True)

    def relayout(self, force: bool = False):
        w = (self.view.viewport().width() if self.view is not None else self.host.width()) or 1400
        sp = self.row.spacing()
        need = max([self.COL_MIN] + [c.minimumSizeHint().width() for c in self.cards])
        # Tek kartlı kategoride kart yarım genişlikte kalsın (tam genişlikte satırlar okunmaz uzar)
        n = max(1, min(3, (w + sp) // (need + sp), max(2, len(self.cards))))
        if n != self._n:
            force = True
        if not force:
            return
        self._n = n
        while self.cols:
            col = self.cols.pop()
            while col.count():
                col.takeAt(0)
            self.row.removeItem(col)
            col.deleteLater()
        heights = [0] * n
        cw = max(1, (w - (n - 1) * self.row.spacing()) // n)
        self.cols = [QVBoxLayout() for _ in range(n)]
        for col in self.cols:
            col.setSpacing(theme.SPACE_1)
            col.setContentsMargins(0, 0, 0, 0)
            self.row.addLayout(col, 1)
        for c in self.cards:
            i = heights.index(min(heights))
            self.cols[i].addWidget(c)
            hfw = c.heightForWidth(cw) if c.hasHeightForWidth() else -1
            heights[i] += hfw if hfw > 0 else c.sizeHint().height()
        for col in self.cols:
            col.addStretch(1)


class _ResizeHook(QObject):
    def __init__(self, parent, fn):
        super().__init__(parent)
        self.fn = fn

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Resize:
            self.fn()
        return False


class SettingsPage(Page):
    model_changed = Signal(object)

    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        self.header("Ayarlar", f"Robot Kol HMI v{VERSION}")
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(theme.SPACE_2)
        menu = QVBoxLayout()
        menu.setContentsMargins(theme.SHADOW, theme.SHADOW, 0, 0)
        menu.setSpacing(theme.SPACE_1)
        self.cat_group = QButtonGroup(self)
        self.cat_group.setExclusive(True)
        self.cat_buttons: dict = {}
        self.cat_stack = QStackedWidget()
        self.cat_stack.setObjectName("pages")
        self.masonries: dict = {}
        self.categories = [key for key, _, _ in CATEGORIES]
        for i, (key, text, sub) in enumerate(CATEGORIES):
            b = QPushButton(f"{text}\n{sub}")
            b.setObjectName("catbtn")
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setAccessibleName(f"Ayarlar: {text}")
            b.setProperty("cat_text", text)
            self.cat_group.addButton(b, i)
            self.cat_buttons[key] = b
            menu.addWidget(b)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            # Sütun sayısı görünen genişliğe uyar; yine de sığmayan (tek sütundan dar) ekranda
            # kesmek yerine yatay kaydırma çıkar.
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            inner = QWidget()
            inner.setObjectName("page")
            # Kartlar içerik boyunda, sütunlar dengeli: her kart en kısa sütunun altına girer.
            self.masonries[key] = _Masonry(inner, scroll)
            scroll.setWidget(inner)
            self.cat_stack.addWidget(scroll)
        menu.addStretch(1)
        self.cat_group.idClicked.connect(lambda i: self.set_category(self.categories[i]))
        menu_host = QWidget()
        menu_host.setObjectName("page")
        menu_host.setLayout(menu)
        menu_host.setFixedWidth(196)
        body.addWidget(menu_host)
        body.addWidget(self.cat_stack, 1)
        self.root.addLayout(body, 1)
        grid = self.masonry = self.masonries["robot"]

        # kinematik
        k = Card("Kinematik model")
        k.body.addWidget(label("3B ikiz, ters kinematik ve zemin koruması bu ölçüleri kullanır. "
                               "Kol boyları Montaj1.STEP'ten, bilek ölçüleri bilek modülü v3.1'den; "
                               "gerçek ölçüyle güncelleyin.",
                               "faint", wrap=True))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(theme.SPACE_1)
        self.f = {}
        half = (len(FIELDS) + 1) // 2           # iki sütun: kart yarı boyda
        for n, (key, text, lo, hi) in enumerate(FIELDS):
            r, c = n % half, 2 * (n // half)
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(1)
            sp.setSuffix(" mm")
            sp.setMinimumWidth(110)
            g.addWidget(label(text, "dim", wrap=True), r, c)
            g.addWidget(sp, r, c + 1)
            self.f[key] = sp
        g.setColumnStretch(0, 1)
        g.setColumnStretch(2, 1)
        k.body.addLayout(g)
        k.body.addWidget(label("Eklem yönü ve sıfır ofseti (motor açısı → model açısı)", "cardtitle"))
        g2 = QGridLayout()
        g2.setHorizontalSpacing(12)
        g2.setVerticalSpacing(theme.SPACE_1)
        g2.setColumnStretch(3, 1)            # kutular gereksiz genişlemesin
        self.sign, self.off = [], []
        for i, j in enumerate(JOINTS):
            g2.addWidget(label(f"{j.key} {j.name}", "dim"), i, 0)
            cb = QComboBox()
            cb.addItems(["+ yön", "− yön (ters)"])
            sp = QDoubleSpinBox()
            sp.setRange(-360, 360)
            sp.setDecimals(2)
            sp.setSuffix(" ° ofset")
            g2.addWidget(cb, i, 1)
            g2.addWidget(sp, i, 2)
            self.sign.append(cb)
            self.off.append(sp)
        k.body.addLayout(g2)
        row = QHBoxLayout()
        b_def = QPushButton("Varsayılana dön")
        b_def.setToolTip("Alanları paketle gelen varsayılan ölçülere döndürür (kaydetmez)")
        b_def.clicked.connect(self._load_defaults)
        b_rev = QPushButton("Geri al")
        b_rev.setIcon(icons.icon("undo", theme.TEXT_DIM))
        b_rev.setToolTip("Alanları kayıtlı değerlere döndürür")
        b_rev.clicked.connect(lambda: self._load(self.ctx.ctl.model))
        b_save = QPushButton("Kaydet ve uygula")
        b_save.setObjectName("primary")
        b_save.setIcon(icons.icon("save", theme.TEXT))
        b_save.clicked.connect(self._save)
        b_home = QPushButton("Home'u dik duruş yap")
        b_home.setToolTip("Kayıtlı home pozunu 0° / 0° / 0° yapar; kol hareket etmez")
        b_home.setIcon(icons.icon("home", theme.TEXT_DIM))
        b_home.clicked.connect(self._reset_home)
        row.addWidget(b_def)
        row.addWidget(b_rev)
        row.addWidget(b_home)
        # Program koşarken model değişirse kol hareketin ortasında başka kinematikle sürülür.
        self._model_btns = [(b_def, b_def.toolTip()), (b_home, b_home.toolTip()), (b_save, "")]
        self._model_busy = None
        row.addStretch(1)
        row.addWidget(b_save)
        k.body.addLayout(row)
        self.kin_card = k
        self.b_save, self.b_rev = b_save, b_rev
        # kaydedilmemiş değişiklik varken Kaydet düğmesinin kenarı yavaşça nabız atar (v1.13)
        self.save_glow = motion.BorderGlow(b_save, theme.ACCENT_HI, radius=theme.RADIUS_MD)
        self._kin_loading = False
        self._kin_dirty = False
        for wdg in list(self.f.values()) + self.off:
            wdg.valueChanged.connect(self._mark_kin_dirty)
        for cb in self.sign:
            cb.currentIndexChanged.connect(self._mark_kin_dirty)
        grid.add(k)

        # sürücü bilgisi
        d = Card("Tahrik (firmware ile aynı, salt okunur)")
        info = (
            ("Redüktör", f"MakerWorld 95265 büyük boy, 20 hatve helisel · {GEAR_RATIO:g}:1"),
            ("Motor", "NEMA17 17HS4401 · TMC2209 STEP/DIR · 1/16 mikroadım"),
            ("Adım / derece", f"{STEPS_PER_DEG:.3f}"),
            ("Heartbeat", f"{HB_PERIOD_S * 1000:.0f} ms (zaman aşımı {HB_TIMEOUT_S * 1000:.0f} ms)"),
            ("Jog dead-man", f"TTL {JOG_TTL_MS} ms"),
            ("Telemetri", f"{1000 // TLM_PERIOD_MS} Hz"),
        )
        gi = QGridLayout()
        gi.setHorizontalSpacing(14)
        for r, (a, b) in enumerate(info):
            gi.addWidget(label(a, "dim"), r, 0)
            gi.addWidget(label(b, "mono", wrap=True), r, 1)
        d.body.addLayout(gi)
        d.body.addWidget(label("Eklem limitleri", "cardtitle"))
        gl = QGridLayout()
        for c, t in enumerate(("Eklem", "Aralık", "Hız", "İvme")):
            gl.addWidget(label(t, "faint"), 0, c)
        for r, j in enumerate(JOINTS, start=1):
            for c, t in enumerate((f"{j.key} {j.name}", f"{j.min_deg:+.0f} … {j.max_deg:+.0f}°",
                                   f"{j.max_vel:g} °/s", f"{j.max_acc:g} °/s²")):
                gl.addWidget(label(t, "mono"), r, c)
        d.body.addLayout(gl)
        grid.add(d)
        grid = self.masonries["motion"]

        # hareket / yörünge
        mv = Card("Hareket ve yörünge")
        self.chk_smooth = addons.ToggleSwitch("Yumuşak MoveJ (S-curve yörünge olarak gönder)")
        self.chk_smooth.setToolTip("MoveJ'yi firmware'in yamuk rampası yerine jerk sınırlı yörünge olarak "
                                   "planlar: daha az titreşim, biraz daha uzun süre.")
        self.chk_smooth.toggled.connect(self._smooth_changed)
        mv.body.addWidget(self.chk_smooth)
        self.lbl_ws = label("", "mono", wrap=True)
        gm = QGridLayout()
        gm.setHorizontalSpacing(14)
        rows = (("S-curve ivme yükselme süresi", f"{ACC_RISE_S * 1000:.0f} ms"),
                ("MoveL uç hızı (%100)", f"{LINEAR_MAX_MM_S:g} mm/s"),
                ("Manuel modda uç hızı sınırı", f"{MANUAL_TCP_MAX_MM_S:g} mm/s (jog, MoveJ, bilek servoları)"),
                ("Köşe yuvarlatma (blend) üst sınırı", f"komşu parçanın %{BLEND_MAX_FRAC * 100:.0f}'i"))
        for r, (a, b) in enumerate(rows):
            gm.addWidget(label(a, "dim"), r, 0)
            gm.addWidget(label(b, "mono"), r, 1)
        mv.body.addLayout(gm)
        mv.body.addWidget(label("Erişilebilir çalışma hacmi", "cardtitle"))
        mv.body.addWidget(self.lbl_ws)
        grid.add(mv)
        grid = self.masonries["system"]

        # güncellemeler
        up = Card("Güncellemeler")
        up.body.addWidget(label("Uygulama GitHub yayınlarını kontrol eder, yeni paketi indirip SHA256 ile "
                                "doğrular. Üst bardaki Güncelle düğmesiyle hemen, düğmeye basmazsanız uygulamayı "
                                "kapatırken sessizce kurulur. Programlar, ölçülmüş ayarlar ve kayıtlar korunur. "
                                "Robot bağlıyken veya program çalışırken kurulum yapılmaz.",
                                "faint", wrap=True))
        gu = QGridLayout()
        gu.setHorizontalSpacing(12)
        gu.setColumnStretch(3, 1)            # kutular gereksiz genişlemesin
        gu.addWidget(label("Yüklü sürüm", "dim"), 0, 0)
        gu.addWidget(label(f"v{VERSION}", "mono"), 0, 1)
        gu.addWidget(label("Kanal", "dim"), 1, 0)
        self.cb_channel = QComboBox()
        self.cb_channel.addItem("Kararlı (etiketli sürüm)", CHANNELS[0])
        self.cb_channel.addItem("Geliştirme (main'deki son değişiklik, varsayılan)", CHANNELS[1])
        self.cb_channel.setToolTip("Geliştirme kanalı, depoya her değişiklik girdiğinde tazelenen "
                                   "'dev' yayınını kullanır: değişiklikler anında gelir, test edilmemiş olabilir.")
        self.cb_channel.currentIndexChanged.connect(self._channel_changed)
        gu.addWidget(self.cb_channel, 1, 1)
        gu.addWidget(label("Erişim anahtarı", "dim"), 2, 0)
        self.ed_token = QLineEdit()
        self.ed_token.setEchoMode(QLineEdit.Password)
        self.ed_token.setPlaceholderText("Depo özelse gerekli (github_pat_…)")
        self.ed_token.setToolTip("GitHub > Settings > Developer settings > Fine-grained tokens: yalnızca bu depo, "
                                 "izin 'Contents: Read-only'. Bu bilgisayarda ayar dosyasında saklanır.")
        self.ed_token.setAccessibleName("GitHub erişim anahtarı")
        self.ed_token.editingFinished.connect(self._token_changed)
        gu.addWidget(self.ed_token, 2, 1)
        up.body.addLayout(gu)
        self.chk_auto = addons.ToggleSwitch("Otomatik kontrol ve indirme (açılışta ve 5 dakikada bir)")
        self.chk_auto.toggled.connect(self._auto_changed)
        up.body.addWidget(self.chk_auto)
        self.chk_exit = addons.ToggleSwitch("İndirilen güncellemeyi uygulama kapanırken kendiliğinden kur")
        self.chk_exit.setToolTip("Kapalıysa yalnızca üst bardaki Güncelle düğmesiyle kurulur.")
        self.chk_exit.toggled.connect(self._exit_install_changed)
        up.body.addWidget(self.chk_exit)
        self.lbl_update = label("—", "faint", wrap=True)
        up.body.addWidget(self.lbl_update)
        # indirme ilerlemesi (v1.13): yalnız indirirken görünür, yüzdeye akarak dolar
        self.update_bar = addons.ProgressBar()
        self.update_bar.setRange(0, 100)
        self.update_bar.setAccessibleName("Güncelleme indirme ilerlemesi")
        self.update_bar.hide()
        up.body.addWidget(self.update_bar)
        ru = QHBoxLayout()
        b_check = QPushButton("Şimdi kontrol et")
        b_check.clicked.connect(self._check_now)
        b_rel = QPushButton("Sürüm notları (GitHub)")
        b_rel.clicked.connect(lambda: os.startfile(RELEASES_PAGE) if hasattr(os, "startfile") else None)
        ru.addWidget(b_check)
        ru.addWidget(b_rel)
        ru.addStretch(1)
        up.body.addLayout(ru)
        grid.add(up)
        # firmware yükleme (esptool; ayrıntı robot_hmi/flasher.py)
        self.fw_card = FirmwareCard(ctx)
        grid.add(self.fw_card)
        grid = self.masonries["files"]

        p = Card("Dosyalar")
        for text, path in (("Veri klasörü", data_dir()), ("Kinematik ayarı", user_config_path()),
                           ("Ayar değişiklik günlüğü", change_log_path()),
                           ("Yedekler", backup.backup_dir()),
                           ("Günlük (log)", os.path.join(data_dir(), "logs"))):
            r = QGridLayout()
            r.setHorizontalSpacing(theme.SPACE_3)
            cap = label(text, "dim")
            cap.setMinimumWidth(120)
            r.addWidget(cap, 0, 0, Qt.AlignTop)
            # Uzun yol, ayraçlardan satır kırabilsin (sıfır genişlikli boşluk): kart taşmasın.
            pl = label(path.replace("\\", "\\\u200b").replace("/", "/\u200b"), "faint", wrap=True)
            pl.setToolTip(path)
            pl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            r.addWidget(pl, 0, 1)
            r.setColumnStretch(1, 1)
            p.body.addLayout(r)
        b_open = QPushButton("Veri klasörünü aç")
        b_open.setIcon(icons.icon("folder", theme.TEXT_DIM))
        b_open.clicked.connect(lambda: os.startfile(data_dir()) if hasattr(os, "startfile") else None)
        b_open.setEnabled(hasattr(os, "startfile"))
        b_open.setToolTip(data_dir() if hasattr(os, "startfile")
                          else "Klasör açma yalnızca Windows'ta çalışır")
        p.body.addWidget(b_open, 0, Qt.AlignLeft)
        grid.add(p)

        # yedekle / geri yükle (fark analizi #5) ve ayar bütünlüğü (#9)
        bk = Card("Yedekle / geri yükle")
        bk.body.addWidget(label("Kinematik ayar, kalibrasyon, programlar ve arayüz tercihleri tek .zip dosyasına "
                                "yazılır; GitHub erişim anahtarı yedeğe girmez. Geri yüklemeden önce mevcut "
                                "durum otomatik yedeklenir, bozuk ya da değiştirilmiş yedek reddedilir.",
                                "faint", wrap=True))
        rb = QHBoxLayout()
        self.b_backup = QPushButton("Yedek al…")
        self.b_backup.setIcon(icons.icon("save", theme.TEXT_DIM))
        self.b_backup.clicked.connect(self._backup_asked)
        self.b_restore = QPushButton("Yedekten geri yükle…")
        self.b_restore.setIcon(icons.icon("undo", theme.TEXT_DIM))
        self.b_restore.setToolTip("Program çalışırken ve robot hareket ederken kapalı")
        self.b_restore.clicked.connect(self._restore_asked)
        rb.addWidget(self.b_backup)
        rb.addWidget(self.b_restore)
        rb.addStretch(1)
        bk.body.addLayout(rb)
        bk.body.addWidget(label("Ayar bütünlüğü", "cardtitle"))
        self.lbl_integrity = label("", "faint", wrap=True)
        bk.body.addWidget(self.lbl_integrity)
        grid.add(bk)
        grid = self.masonries["tool"]

        # gripper (fw0.11): servo uç açıları; cihaza µs olarak hemen gönderilir (fw0.15: tutarken de)
        gc = Card("Gripper")
        gc.body.addWidget(label("MG90S servo gripper, sinyal GPIO32; firmware'de \"Bilek ve gripper\" "
                                "profili yüklü olmalı. Açılar Arduino Servo.attach(pin, 500, 2400) ile aynı "
                                "ölçekte. Kapalı açıyı mekanizmanın dayandığı yerin birkaç derece gerisinde "
                                "tutun: servo boşuna zorlanmasın. Aç düğmesi kapatıyorsa iki açıyı yer değiştirin "
                                "(mekanizma hangi yöne takıldıysa kapalı açı küçük de olabilir).", "faint", wrap=True))
        gg = QGridLayout()
        gg.setHorizontalSpacing(14)
        gg.setColumnStretch(2, 1)
        self.sp_grip_closed = QSpinBox()
        self.sp_grip_open = QSpinBox()
        self.lbl_grip_us = label("", "mono")
        for r, (text, sp) in enumerate((("Tam kapalı açı", self.sp_grip_closed), ("Tam açık açı", self.sp_grip_open))):
            sp.setRange(0, 180)
            sp.setSingleStep(1)
            sp.setSuffix(" °")
            sp.setKeyboardTracking(False)
            sp.valueChanged.connect(self._grip_us_text)
            gg.addWidget(label(text, "dim"), r, 0)
            gg.addWidget(sp, r, 1)
        gg.addWidget(label("Servo darbesi", "dim"), 2, 0)
        gg.addWidget(self.lbl_grip_us, 2, 1)
        gg.addWidget(label("Hız (firmware)", "dim"), 3, 0)
        gg.addWidget(label(f"Aç/Kapat tam strok {100.0 / GRIPPER_SPEED_PCT_S:g} sn; Tut'ta son %"
                           f"{GRIPPER_SLOW_ZONE_PCT:g} {GRIPPER_SLOW_PCT_S:g} %/s", "mono", wrap=True), 3, 1)
        gc.body.addLayout(gg)
        b_grip = QPushButton("Uygula")
        b_grip.clicked.connect(self._grip_apply)
        gc.body.addWidget(b_grip, 0, Qt.AlignLeft)
        self.lbl_grip = label("", "faint", wrap=True)
        gc.body.addWidget(self.lbl_grip)
        grid.add(gc)

        # J4 bilek servosu (fw0.12): orta darbe ve sınırlar; cihaza J4 serbestken gönderilir
        jc = Card("J4 · Bilek")
        jc.body.addWidget(label("MG996R, sinyal GPIO23; bileği ön kol ekseni etrafında döndürür (roll). "
                                "Orta darbe, 0°'de gripper çenelerinin yatay durduğu değere ayarlanır. "
                                f"Mekanik sınır verilmedi: varsayılan {J4_MIN_DEG:.0f}..{J4_MAX_DEG:.0f}°, "
                                "kablo ya da çarpma varsa daraltın.", "faint", wrap=True))
        jg = QGridLayout()
        jg.setHorizontalSpacing(14)
        jg.setColumnStretch(2, 1)
        self.sp_j4_center = QSpinBox()
        self.sp_j4_center.setRange(J4_CENTER_MIN, J4_CENTER_MAX)
        self.sp_j4_center.setSingleStep(5)
        self.sp_j4_center.setSuffix(" µs")
        self.sp_j4_min, self.sp_j4_max = QSpinBox(), QSpinBox()
        for sp in (self.sp_j4_min, self.sp_j4_max):
            sp.setRange(int(J4_MIN_DEG), int(J4_MAX_DEG))
            sp.setSingleStep(5)
            sp.setSuffix(" °")
        for sp in (self.sp_j4_center, self.sp_j4_min, self.sp_j4_max):
            sp.setKeyboardTracking(False)
        for r, (text, w) in enumerate((("Orta darbe (0°)", self.sp_j4_center), ("Alt sınır", self.sp_j4_min),
                                       ("Üst sınır", self.sp_j4_max))):
            jg.addWidget(label(text, "dim"), r, 0)
            jg.addWidget(w, r, 1)
        jg.addWidget(label("Ölçek / hız (firmware)", "dim"), 3, 0)
        jg.addWidget(label(f"{J4_US_PER_DEG:.2f} µs/°; en çok {J4_MAX_VEL_DEG_S:g} °/s (%100 hızda)", "mono",
                           wrap=True), 3, 1)
        jc.body.addLayout(jg)
        b_j4 = QPushButton("Uygula")
        b_j4.clicked.connect(self._j4_apply)
        jc.body.addWidget(b_j4, 0, Qt.AlignLeft)
        self.lbl_j4 = label("", "faint", wrap=True)
        jc.body.addWidget(self.lbl_j4)
        grid.add(jc)
        self.set_category("robot")
        self._narrow_inputs()
        for log in self.fw_card.findChildren(QPlainTextEdit):     # yükleme günlüğü kartı uzatmasın
            log.setMaximumHeight(120)
        self._load(ctx.ctl.model)
        self.load_prefs()
        self.show_integrity()

    def load_prefs(self):
        """Tercihlerden (hmi.ini) gripper, J4, hareket ve güncelleme ayarlarını yükler ve cihaza uygular."""
        self._loading_prefs = True
        try:
            self._load_prefs()
        finally:
            self._loading_prefs = False

    def _load_prefs(self):
        ctx = self.ctx
        prefs = getattr(ctx.window, "prefs", None)
        closed, opened = GRIPPER_CLOSED_DEG, GRIPPER_OPEN_DEG
        if prefs is not None:
            try:
                closed = int(prefs.value("gripper/closed_deg", GRIPPER_CLOSED_DEG))
                opened = int(prefs.value("gripper/open_deg", GRIPPER_OPEN_DEG))
            except (TypeError, ValueError):
                closed, opened = GRIPPER_CLOSED_DEG, GRIPPER_OPEN_DEG
        if not (0 <= closed <= 180 and 0 <= opened <= 180) or \
                not ctx.ctl.set_gripper_cal(grip_deg_to_us(closed), grip_deg_to_us(opened)).ok:   # bozuk kayıt
            closed, opened = GRIPPER_CLOSED_DEG, GRIPPER_OPEN_DEG
            ctx.ctl.set_gripper_cal(grip_deg_to_us(closed), grip_deg_to_us(opened))
        self.sp_grip_closed.setValue(closed)
        self.sp_grip_open.setValue(opened)
        self._grip_us_text()
        j4 = (J4_US_CENTER_DEFAULT, J4_MIN_DEG, J4_MAX_DEG)
        if prefs is not None:
            try:
                j4 = (int(prefs.value("j4/center_us", J4_US_CENTER_DEFAULT)),
                      int(prefs.value("j4/min_deg", J4_MIN_DEG)), int(prefs.value("j4/max_deg", J4_MAX_DEG)))
            except (TypeError, ValueError):
                pass
        if not ctx.ctl.set_j4_cal(*j4).ok:                       # bozuk kayıt: varsayılan
            j4 = (J4_US_CENTER_DEFAULT, J4_MIN_DEG, J4_MAX_DEG)
            ctx.ctl.set_j4_cal(*j4)
        self.sp_j4_center.setValue(int(j4[0]))
        self.sp_j4_min.setValue(int(j4[1]))
        self.sp_j4_max.setValue(int(j4[2]))
        if prefs is not None:
            self.chk_smooth.setChecked(str(prefs.value("motion/smooth_movej", "false")).lower() == "true")
            # Sinyaller kapalı yüklenir: pencere henüz güncelleme servisini kurmadı
            ch = str(prefs.value("update/channel", DEFAULT_CHANNEL))
            self.cb_channel.blockSignals(True)
            self.cb_channel.setCurrentIndex(1 if ch == "dev" else 0)
            self.cb_channel.blockSignals(False)
            self.chk_auto.blockSignals(True)
            self.chk_auto.setChecked(str(prefs.value("update/auto", "true")).lower() == "true")
            self.chk_auto.blockSignals(False)
            self.chk_exit.blockSignals(True)
            self.chk_exit.setChecked(str(prefs.value("update/install_on_exit", "true")).lower() == "true")
            self.chk_exit.blockSignals(False)
            self.ed_token.blockSignals(True)
            self.ed_token.setText(str(prefs.value("update/token", "") or ""))
            self.ed_token.blockSignals(False)

    # ---------------------------------------------------------- güncellemeler
    def update_status(self, text: str):
        self.lbl_update.setText(text)

    def update_progress(self, pct: int):
        """UpdateService.progress: indirme yüzdesi. %100'de kısa süre dolu kalır, sonra gizlenir."""
        self.update_bar.show()
        self.update_bar.setValue(int(pct))
        if pct >= 100:
            QTimer.singleShot(1200, self.update_bar.hide)

    def _channel_changed(self, idx: int):
        w = self.ctx.window
        if hasattr(w, "set_update_channel"):
            w.set_update_channel(self.cb_channel.itemData(idx))
            self.update_status("Kanal değişti; 'Şimdi kontrol et' ile bakabilirsiniz.")

    def _auto_changed(self, on: bool):
        w = self.ctx.window
        if hasattr(w, "set_auto_update"):
            w.set_auto_update(bool(on))

    def _exit_install_changed(self, on: bool):
        prefs = getattr(self.ctx.window, "prefs", None)
        if prefs is not None:
            prefs.setValue("update/install_on_exit", bool(on))

    def _token_changed(self):
        w = self.ctx.window
        if hasattr(w, "set_update_token"):
            w.set_update_token(self.ed_token.text())
            self.update_status("Erişim anahtarı kaydedildi; 'Şimdi kontrol et' ile deneyin."
                               if self.ed_token.text().strip() else "Erişim anahtarı silindi.")

    def _check_now(self):
        w = self.ctx.window
        if hasattr(w, "check_updates") and not w.check_updates(manual=True):
            self.update_status("Kontrol zaten sürüyor ya da güncelleme indirilmiş.")

    def refresh(self, s):
        self.fw_card.refresh(s)
        why = self._restore_blocked()
        if why != getattr(self, "_restore_why", None):      # her karede ipucu kurmak arayüzü yoruyordu
            self._restore_why = why
            self.b_restore.setEnabled(not why)
            self.b_restore.setToolTip(why or "Doğrulanmış yedeği geri yükler (önce mevcut durum yedeklenir)")
        busy = self.ctx.ctl.runner.active
        if busy != self._model_busy:
            self._model_busy = busy
            for b, tip in self._model_btns:
                b.setEnabled(not busy)
                b.setToolTip(MODEL_BUSY_TIP if busy else tip)
        if not s.connected:
            txt = "Bağlı değil: ayar bağlanınca cihaza gönderilir."
        elif not s.has_tlm:
            txt = ""
        elif not s.has_gripper:
            txt = "Bağlı cihazda gripper yok (varsayılan firmware)."
        else:
            txt = "Cihazda gripper var." + (" Ayar, gripper Bırak ile serbest kalınca gönderilir."
                                            if s.grip_state in ("H", "M") else "")
        if self.lbl_grip.text() != txt:
            self.lbl_grip.setText(txt)
        if not s.connected:
            txt = "Bağlı değil: ayar bağlanınca cihaza gönderilir."
        elif not s.has_tlm:
            txt = ""
        elif not s.has_j4:
            txt = "Bağlı cihazda J4 yok (Bilek ve gripper profilini yükleyin)."
        else:
            txt = "Cihazda J4 var." + (" Ayar, J4 Bırak ile serbest kalınca gönderilir."
                                       if s.j4_state in ("H", "M") else "")
        if self.lbl_j4.text() != txt:
            self.lbl_j4.setText(txt)

    def _j4_apply(self):
        if not self.ctx.require_engineer("J4 ayarı"):
            return
        c, mn, mx = self.sp_j4_center.value(), self.sp_j4_min.value(), self.sp_j4_max.value()
        r = self.ctx.ctl.set_j4_cal(c, mn, mx)
        if not self.ctx.report(r, f"J4: orta {c} µs, sınır {mn}..{mx}°"):
            return
        prefs = getattr(self.ctx.window, "prefs", None)
        if prefs is not None:
            prefs.setValue("j4/center_us", c)
            prefs.setValue("j4/min_deg", mn)
            prefs.setValue("j4/max_deg", mx)

    def _grip_us_text(self, *_):
        c, o = self.sp_grip_closed.value(), self.sp_grip_open.value()
        self.lbl_grip_us.setText(f"kapalı {grip_deg_to_us(c)} µs, açık {grip_deg_to_us(o)} µs")

    def _grip_apply(self):
        if not self.ctx.require_engineer("gripper ayarı"):
            return
        c, o = self.sp_grip_closed.value(), self.sp_grip_open.value()
        r = self.ctx.ctl.set_gripper_cal(grip_deg_to_us(c), grip_deg_to_us(o))
        if not self.ctx.report(r, f"Gripper açıları: kapalı {c}°, açık {o}°"):
            return
        prefs = getattr(self.ctx.window, "prefs", None)
        if prefs is not None:
            prefs.setValue("gripper/closed_deg", c)
            prefs.setValue("gripper/open_deg", o)

    def _smooth_changed(self, on: bool):
        if not getattr(self, "_loading_prefs", False) and not self.ctx.require_engineer("hareket ayarı"):
            self.chk_smooth.blockSignals(True)
            self.chk_smooth.setChecked(not on)
            self.chk_smooth.blockSignals(False)
            return
        self.ctx.ctl.smooth_movej = bool(on)
        prefs = getattr(self.ctx.window, "prefs", None)
        if prefs is not None:
            prefs.setValue("motion/smooth_movej", bool(on))

    # ---------------------------------------------------------- yedek ve bütünlük
    def _prefs(self):
        return getattr(self.ctx.window, "prefs", None)

    def prefs_dict(self) -> dict:
        prefs = self._prefs()
        if prefs is None:
            return {}
        return {k: prefs.value(k) for k in prefs.allKeys()}

    INTEGRITY_TEXT = {
        "ok": "✓ Kinematik ayar dosyası son kaydedildiği gibi (SHA256 özeti doğru).",
        "missing": "Ayar dosyası henüz yok: paketle gelen tasarım ölçüleri kullanılıyor.",
        "unsigned": "Ayar dosyasının özeti yok (eski sürüm kaydetmiş). Bir sonraki kayıtta özet yazılır.",
        "changed": "⚠ Ayar dosyası uygulama dışında değişmiş: değerleri Robot kategorisinde kontrol edin, "
                   "doğruysa 'Kaydet ve uygula' ile onaylayın.",
    }

    def show_integrity(self) -> str:
        state = config_integrity()
        self.lbl_integrity.setText(self.INTEGRITY_TEXT[state] + " Her kayıt değişiklik günlüğüne yazılır "
                                   f"({os.path.basename(change_log_path())}).")
        return state

    def backup_to(self, path: str) -> str:
        try:
            out = backup.make_backup(path, self.prefs_dict())
        except OSError as e:
            self.ctx.notify("error", f"Yedek yazılamadı: {e}")
            return ""
        self.ctx.notify("ok", f"Yedek alındı: {os.path.basename(out)}")
        motion.play_tick_icon(self.b_backup, theme.OK_LED, restore=icons.icon("save", theme.TEXT_DIM))
        return out

    def _backup_asked(self):
        os.makedirs(backup.backup_dir(), exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(self, "Yedek al", backup.default_backup_path(),
                                              "Robot HMI yedeği (*.zip)")
        if path:
            self.backup_to(path if path.lower().endswith(".zip") else path + ".zip")

    def _restore_asked(self):
        os.makedirs(backup.backup_dir(), exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(self, "Yedekten geri yükle", backup.backup_dir(),
                                              "Robot HMI yedeği (*.zip)")
        if path:
            self.restore_from(path)

    def _restore_blocked(self) -> str:
        s = self.ctx.store.snapshot()
        if self.ctx.ctl.runner.active:
            return "Program çalışıyor: geri yükleme için önce programı durdurun."
        if s.connected and s.moving:
            return "Kol hareket ediyor: durmasını bekleyin."
        return ""

    def restore_from(self, path: str) -> bool:
        """Yedeği doğrular, onay ister, yazar; model ve tercihler hemen uygulanır."""
        why = self._restore_blocked()
        if why:
            self.ctx.notify("warn", why)
            return False
        if not self.ctx.require_engineer("yedekten geri yükleme"):
            return False
        info = backup.inspect_backup(path)
        if not info.ok:
            self.ctx.notify("error", info.reason)
            return False
        when = f" ({info.created}, v{info.app_version})" if info.created else ""
        if not self.ctx.confirm("Yedekten geri yükle",
                                f"{os.path.basename(path)}{when} geri yüklenecek: {info.summary}. Mevcut kinematik "
                                "ayar ve kalibrasyonun yerine geçer, aynı adlı programların üzerine yazılır. "
                                "Mevcut durum önce otomatik yedeklenir. Referans (home) gerekebilir. Devam?",
                                "Geri yükle", danger=True):
            return False
        try:
            before = backup.restore_backup(info, self.prefs_dict())
        except (OSError, ValueError) as e:
            self.ctx.notify("error", f"Geri yüklenemedi: {e}")
            return False
        prefs = self._prefs()
        if prefs is not None:
            for k, v in info.prefs.items():
                prefs.setValue(k, v)
            prefs.sync()
        self.load_prefs()
        self._load(info.model)
        self.model_changed.emit(info.model)
        self.show_integrity()
        self.ctx.notify("ok", f"Yedek geri yüklendi ({info.summary}). Önceki durum: {os.path.basename(before)}")
        return True

    def set_category(self, key: str):
        """Soldaki menüden kategori seç (ör. 'system': firmware önerisi gelince oraya açılır)."""
        i = self.categories.index(key)
        self.cat_stack.setCurrentIndex(i)
        self.cat_buttons[key].setChecked(True)

    @property
    def category(self) -> str:
        return self.categories[self.cat_stack.currentIndex()]

    def _mark_cat(self, key: str, mark: bool):
        """Kaydedilmemiş değişiklik olan kategorinin adının yanında nokta."""
        b = self.cat_buttons[key]
        text, sub = b.property("cat_text"), b.text().split("\n", 1)[1]
        b.setText(f"{text}{'  •' if mark else ''}\n{sub}")

    def _mark_kin_dirty(self, *_):
        if self._kin_loading or self._kin_dirty:
            return
        self._kin_dirty = True
        self.kin_card.set_title_suffix("· kaydedilmedi")
        self.save_glow.pulse()
        self._mark_cat("robot", True)
        set_role(self.b_save, "primary")

    def _clear_kin_dirty(self):
        self._kin_dirty = False
        self.kin_card.set_title_suffix("")
        if hasattr(self, "save_glow"):
            self.save_glow.stop()
        self._mark_cat("robot", False)

    @property
    def kin_dirty(self) -> bool:
        return self._kin_dirty

    def _load_defaults(self):
        if self._model_locked() or not self.ctx.require_engineer("kinematik ayarı"):
            return
        if not self.ctx.confirm("Varsayılana dön",
                                "Alanlar paketle gelen varsayılan ölçülere dönecek. Ölçülen değerler "
                                "alanlardan silinir (kaydedene kadar dosyaya yazılmaz). Devam?",
                                "Varsayılanları yükle"):
            return
        self._load(KinematicModel())
        self._mark_kin_dirty()

    def _narrow_inputs(self):
        """Giriş kutuları içerik kadar: tam kart genişliğine yayılmasın."""
        for w in self.findChildren(QAbstractSpinBox):
            w.setMaximumWidth(200)
        for w in self.findChildren(QComboBox):
            w.setMaximumWidth(380)
        for w in self.findChildren(QLineEdit):
            if not isinstance(w.parent(), (QAbstractSpinBox, QComboBox)):
                w.setMaximumWidth(380)

    def _load(self, m: KinematicModel):
        self._kin_loading = True
        try:
            for key, sp in self.f.items():
                sp.setValue(getattr(m, key))
            for cb, sp, jm in zip(self.sign, self.off, m.maps):
                cb.setCurrentIndex(0 if jm.sign > 0 else 1)
                sp.setValue(jm.offset_deg)
        finally:
            self._kin_loading = False
        self._base = m
        self._clear_kin_dirty()
        self._show_workspace(m)

    def set_model(self, m: KinematicModel):
        """Model başka yerde değişti (Kalibrasyon 'Ayara yaz', uyum, home): alanlar onu göstersin.

        Eskiden alanlar yalnız açılışta yükleniyordu; kalibrasyondan sonra 'Kaydet ve uygula'
        ölçülen l3 / yanal ofseti eski değerlerle eziyordu. Kaydedilmemiş elle değişiklik varsa
        yalnız modelde gerçekten değişen alanlar güncellenir, kullanıcının diğer düzenlemeleri kalır."""
        base = getattr(self, "_base", None)
        if base is None or not self._kin_dirty:
            self._load(m)
            return
        self._kin_loading = True
        try:
            for key, sp in self.f.items():
                if getattr(m, key) != getattr(base, key):
                    sp.setValue(getattr(m, key))
            for cb, sp, jm, jb in zip(self.sign, self.off, m.maps, base.maps):
                if jm.sign != jb.sign:
                    cb.setCurrentIndex(0 if jm.sign > 0 else 1)
                if jm.offset_deg != jb.offset_deg:
                    sp.setValue(jm.offset_deg)
        finally:
            self._kin_loading = False
        self._base = m
        self._show_workspace(m)

    def _show_workspace(self, m: KinematicModel):
        sec = workspace_section(m)
        inner, outer = abs(m.l2 - m.l3_eff), m.l2 + m.l3_eff
        self.lbl_ws.setText(f"Omuzdan erişim {inner:.0f} … {outer:.0f} mm · taban dönüşü "
                            f"{JOINTS[0].min_deg:+.0f} … {JOINTS[0].max_deg:+.0f}° · "
                            f"kesit alanı {sec.area / 1e4:.0f} cm² · tekillikten uzak kesit "
                            f"{sec.safe.sum() / max(1, sec.reach.sum()) * 100:.0f}% "
                            f"(Kontrol sayfasında 3B 'Hacim' düğmesi)")

    def _model_locked(self) -> bool:
        if self.ctx.ctl.runner.active:
            self.ctx.notify("warn", MODEL_BUSY_TIP)
            return True
        return False

    def _reset_home(self):
        if self._model_locked() or not self.ctx.require_engineer("home pozunu değiştirmek"):
            return
        if not self.ctx.confirm("Home'u dik duruş yap",
                                "Kayıtlı home pozu 0° / 0° / 0° olacak. Önceki home pozu kaybolur ve "
                                "\"Home'a git\" bundan sonra dik duruşa gider. Devam?",
                                "Home'u sıfırla", danger=True):
            return
        m = replace(self.ctx.ctl.model, home=(0.0, 0.0, 0.0))
        try:
            save_model(m, source="Ayarlar: home dik duruş")
        except OSError as e:
            self.ctx.notify("error", f"Home kaydedilemedi: {e}")
            return
        self.model_changed.emit(m)
        self.ctx.notify("ok", "Home: dik duruş (0°)")

    def _save(self):
        if self._model_locked() or not self.ctx.require_engineer("kinematik ayarı kaydetmek"):
            return
        d = {key: sp.value() for key, sp in self.f.items()}
        d["maps"] = [{"sign": 1.0 if cb.currentIndex() == 0 else -1.0, "offset_deg": sp.value()}
                     for cb, sp in zip(self.sign, self.off)]
        d["home"] = list(self.ctx.ctl.model.home)              # home pozu Kontrol sayfasından yönetilir
        try:
            m = KinematicModel.from_dict(d)
            path = save_model(m, source="Ayarlar")
        except (ValueError, OSError) as e:
            self.ctx.notify("error", f"Ayar kaydedilemedi: {e}")
            return
        self._clear_kin_dirty()
        self.model_changed.emit(m)
        self.ctx.notify("ok", f"Kinematik ayarı kaydedildi ve uygulandı ({os.path.basename(path)})")

"""Ayarlar sayfası: kinematik model (şema doğrulamalı, atomik kayıt), hareket, sürücü bilgisi,
firmware yükleme, dosya konumları."""
from __future__ import annotations

import os
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ...config import (ACC_RISE_S, APP_VERSION, BLEND_MAX_FRAC, GEAR_RATIO, HB_PERIOD_S, HB_TIMEOUT_S,
                       JOG_TTL_MS, JOINTS, LINEAR_MAX_MM_S, STEPS_PER_DEG, TLM_PERIOD_MS, data_dir)
from ...kinematics import KinematicModel, save_model, user_config_path
from ...workspace import section as workspace_section
from .. import icons, theme
from ..firmware_card import FirmwareCard
from ..widgets import Card, label
from .base import Ctx, Page

FIELDS = (("h1", "Taban → omuz (J2) yüksekliği", 1, 2000),
          ("a1", "Omuz yatay ofseti", -1000, 1000),
          ("lateral", "Yanal ofset (kol düzlemi, + sol)", -300, 300),
          ("l2", "Üst kol J2 → J3", 1, 2000),
          ("l3", "Ön kol J3 → TCP", 1, 2000),
          ("floor_z", "Zemin yüksekliği", -2000, 2000),
          ("clearance", "Zemin güvenlik payı", 0, 500))


class SettingsPage(Page):
    model_changed = Signal(object)

    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        self.header("Ayarlar", f"Robot Kol HMI v{APP_VERSION}")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        inner.setObjectName("page")
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setSpacing(14)
        scroll.setWidget(inner)
        self.root.addWidget(scroll, 1)

        # kinematik
        k = Card("Kinematik model")
        k.body.addWidget(label("3B ikiz, ters kinematik ve zemin koruması bu ölçüleri kullanır. "
                               "Değerler STEP'ten alındı; J3 → TCP öneridir, gerçek ölçüyle güncelleyin.",
                               "faint", wrap=True))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        self.f = {}
        for r, (key, text, lo, hi) in enumerate(FIELDS):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(1)
            sp.setSuffix(" mm")
            sp.setMinimumWidth(130)
            g.addWidget(label(text, "dim"), r, 0)
            g.addWidget(sp, r, 1)
            self.f[key] = sp
        k.body.addLayout(g)
        k.body.addWidget(label("Eklem yönü ve sıfır ofseti (motor açısı → model açısı)", "cardtitle"))
        g2 = QGridLayout()
        g2.setHorizontalSpacing(12)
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
        b_def.clicked.connect(lambda: self._load(KinematicModel()))
        b_rev = QPushButton("Geri al")
        b_rev.clicked.connect(lambda: self._load(self.ctx.ctl.model))
        b_save = QPushButton("Kaydet ve uygula")
        b_save.setObjectName("primary")
        b_save.setIcon(icons.icon("save", theme.TEXT))
        b_save.clicked.connect(self._save)
        b_home = QPushButton("Home'u dik duruş yap")
        b_home.setToolTip("Kayıtlı home pozunu 0° / 0° / 0° yapar; kol hareket etmez")
        b_home.clicked.connect(self._reset_home)
        row.addWidget(b_def)
        row.addWidget(b_rev)
        row.addWidget(b_home)
        row.addStretch(1)
        row.addWidget(b_save)
        k.body.addLayout(row)
        grid.addWidget(k, 0, 0, 2, 1)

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
        grid.addWidget(d, 0, 1)

        # hareket / yörünge
        mv = Card("Hareket ve yörünge")
        self.chk_smooth = QCheckBox("Yumuşak MoveJ (S-curve yörünge olarak gönder)")
        self.chk_smooth.setToolTip("MoveJ'yi firmware'in yamuk rampası yerine jerk sınırlı yörünge olarak "
                                   "planlar: daha az titreşim, biraz daha uzun süre.")
        self.chk_smooth.toggled.connect(self._smooth_changed)
        mv.body.addWidget(self.chk_smooth)
        self.lbl_ws = label("", "mono", wrap=True)
        gm = QGridLayout()
        gm.setHorizontalSpacing(14)
        rows = (("S-curve ivme yükselme süresi", f"{ACC_RISE_S * 1000:.0f} ms"),
                ("MoveL uç hızı (%100)", f"{LINEAR_MAX_MM_S:g} mm/s"),
                ("Köşe yuvarlatma (blend) üst sınırı", f"komşu parçanın %{BLEND_MAX_FRAC * 100:.0f}'i"))
        for r, (a, b) in enumerate(rows):
            gm.addWidget(label(a, "dim"), r, 0)
            gm.addWidget(label(b, "mono"), r, 1)
        mv.body.addLayout(gm)
        mv.body.addWidget(label("Erişilebilir çalışma hacmi", "cardtitle"))
        mv.body.addWidget(self.lbl_ws)
        grid.addWidget(mv, 1, 1)

        # firmware yükleme (esptool; ayrıntı robot_hmi/flasher.py)
        self.fw_card = FirmwareCard(ctx)
        grid.addWidget(self.fw_card, 2, 0)

        p = Card("Dosyalar")
        for text, path in (("Veri klasörü", data_dir()), ("Kinematik ayarı", user_config_path()),
                           ("Günlük (log)", os.path.join(data_dir(), "logs"))):
            r = QHBoxLayout()
            r.addWidget(label(text, "dim"))
            r.addStretch(1)
            r.addWidget(label(path, "faint"))
            p.body.addLayout(r)
        b_open = QPushButton("Veri klasörünü aç")
        b_open.setIcon(icons.icon("folder", theme.TEXT_DIM))
        b_open.clicked.connect(lambda: os.startfile(data_dir()) if hasattr(os, "startfile") else None)
        p.body.addWidget(b_open, 0, Qt.AlignLeft)
        grid.addWidget(p, 2, 1)
        grid.setRowStretch(3, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self._load(ctx.ctl.model)
        prefs = getattr(ctx.window, "prefs", None)
        if prefs is not None:
            self.chk_smooth.setChecked(str(prefs.value("motion/smooth_movej", "false")).lower() == "true")

    def refresh(self, s):
        self.fw_card.refresh(s)

    def _smooth_changed(self, on: bool):
        self.ctx.ctl.smooth_movej = bool(on)
        prefs = getattr(self.ctx.window, "prefs", None)
        if prefs is not None:
            prefs.setValue("motion/smooth_movej", bool(on))

    def _load(self, m: KinematicModel):
        for key, sp in self.f.items():
            sp.setValue(getattr(m, key))
        for cb, sp, jm in zip(self.sign, self.off, m.maps):
            cb.setCurrentIndex(0 if jm.sign > 0 else 1)
            sp.setValue(jm.offset_deg)
        self._show_workspace(m)

    def _show_workspace(self, m: KinematicModel):
        sec = workspace_section(m)
        inner, outer = abs(m.l2 - m.l3), m.l2 + m.l3
        self.lbl_ws.setText(f"Omuzdan erişim {inner:.0f} … {outer:.0f} mm · taban dönüşü "
                            f"{JOINTS[0].min_deg:+.0f} … {JOINTS[0].max_deg:+.0f}° · "
                            f"kesit alanı {sec.area / 1e4:.0f} cm² · tekillikten uzak kesit "
                            f"{sec.safe.sum() / max(1, sec.reach.sum()) * 100:.0f}% "
                            f"(Kontrol sayfasında 3B 'Hacim' düğmesi)")

    def _reset_home(self):
        m = replace(self.ctx.ctl.model, home=(0.0, 0.0, 0.0))
        try:
            save_model(m)
        except OSError as e:
            self.ctx.notify("error", f"Home kaydedilemedi: {e}")
            return
        self.model_changed.emit(m)
        self.ctx.notify("ok", "Home: dik duruş (0°)")

    def _save(self):
        d = {key: sp.value() for key, sp in self.f.items()}
        d["maps"] = [{"sign": 1.0 if cb.currentIndex() == 0 else -1.0, "offset_deg": sp.value()}
                     for cb, sp in zip(self.sign, self.off)]
        d["home"] = list(self.ctx.ctl.model.home)              # home pozu Kontrol sayfasından yönetilir
        try:
            m = KinematicModel.from_dict(d)
            path = save_model(m)
        except (ValueError, OSError) as e:
            self.ctx.notify("error", f"Ayar kaydedilemedi: {e}")
            return
        self.model_changed.emit(m)
        self.ctx.notify("ok", f"Kinematik ayarı kaydedildi ve uygulandı ({os.path.basename(path)})")

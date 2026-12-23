"""Kalibrasyon sihirbazı: redüktör oranı, eklem limitleri, l3 / yanal ofset, çok noktalı uyum.

Hesap `robot_hmi/calibration.py` içindedir (saf numpy); bu sayfa yalnızca ölçüm toplar,
sonucu `robot_config.json` ile `calibration.json`'a yazar ve Markdown rapor üretir.
Adımlar bağımsızdır: yalnızca yapılabilen adım yapılır, gerisi boş kalır.
"""
from __future__ import annotations

import json
import os
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout,
                               QHeaderView, QListWidget, QPlainTextEdit, QPushButton, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...calibration import (FIT_PARAMS, LIMIT_MARGIN_DEG, CalibrationResult, Sample, fit_model,
                            l3_from_upright, lateral_from_upright, limit_delta, limits_from_probe,
                            point_errors, ratio_from_turn, rms)
from ...config import GEAR_RATIO, JOINTS, data_dir
from ...kinematics import atomic_write_text, save_model
from ...report import build_report, save_report
from .. import addons, fx, icons, motion, theme
from ..widgets import Card, label
from .base import Ctx, Page

MODEL_BUSY_TIP = "Program çalışıyor: kinematik ayarı değiştirmek için önce programı durdurun."

STEPS = ("Hazırlık", "Redüktör oranı", "Eklem limitleri", "l3 ve yanal ofset",
         "Çok noktalı uyum", "Özet ve kayıt")
CAL_FILE = "calibration.json"
PREP = """Bu sihirbaz dört ölçümü toplar ve sonucu yazar. Ölçüm için gerekenler:

• Açıölçer veya dijital eğim ölçer (redüktör oranı ve eklem limitleri için)
• Cetvel veya kumpas (l3 ve yanal ofset için)
• Kol bağlı, motorlar açık, referans (home) alınmış olmalı
• Hız çarpanı %10–%25; eliniz E-STOP'un üzerinde

Arayüzdeki şu değerler henüz doğrulanmadı ve bu sihirbaz onları ölçmek için var:
redüktör oranı 38.4:1, eklem limitleri, l3 = 251.1 mm (J3 → J4 servo üstü), yanal ofset = 40.9 mm
(ikisi de Montaj1.STEP tasarım ölçüsü).

Adımlar bağımsızdır: yalnızca bugün ölçebildiğinizi ölçün, sonra kaldığınız yerden devam edin.
Ölçülen l3 ve yanal ofset doğrudan ayar dosyasına yazılır; redüktör oranı ve eklem limitleri
koda gömülü olduğu için rapora yazılır ve kaynakta güncellenmesi gerekir."""


def _spin(lo, hi, dec=2, suffix="", val=0.0, step=1.0) -> QDoubleSpinBox:
    sp = QDoubleSpinBox()
    sp.setRange(lo, hi)
    sp.setDecimals(dec)
    sp.setSingleStep(step)
    sp.setSuffix(suffix)
    sp.setValue(val)
    sp.setMinimumWidth(120)
    return sp


class CalibrationPage(Page):
    model_changed = Signal(object)

    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        self.cal = CalibrationResult()
        self._angles = (0.0,) * len(JOINTS)
        self._ready = False
        self._move_btns = []                  # MoveJ düğmeleri: yalnız hareket hazırken etkin
        self.header("Kalibrasyon", "Ölçülen değerleri modele ve rapora yazar. Donanım gerekir.")

        body = QHBoxLayout()
        self.steps = QListWidget()
        self.steps.setMinimumWidth(150)
        self.steps.setMaximumWidth(220)
        self.steps.setAccessibleName("Kalibrasyon adımları")
        self.steps.addItems([f"{i + 1}. {t}" for i, t in enumerate(STEPS)])
        self.steps.setSelectionMode(QAbstractItemView.SingleSelection)
        self.steps.currentRowChanged.connect(self._goto)
        body.addWidget(self.steps)
        self.stack = QStackedWidget()
        for build in (self._page_prep, self._page_ratio, self._page_limits, self._page_lengths,
                      self._page_fit, self._page_summary):
            self.stack.addWidget(build())
        body.addWidget(self.stack, 1)
        self.root.addLayout(body, 1)

        nav = QHBoxLayout()
        # adımlar arası akan ilerleme çubuğu (v1.13)
        self.step_bar = addons.ProgressBar()
        self.step_bar.setRange(0, 100)
        self.step_bar.setFixedWidth(160)
        self.step_bar.setAccessibleName("Kalibrasyon ilerlemesi")
        nav.addWidget(self.step_bar, 0, Qt.AlignVCenter)
        self.hint = label("", "faint", wrap=True)
        self.b_prev = QPushButton("← Geri")
        self.b_prev.setToolTip("Önceki adım")
        self.b_next = QPushButton("İleri →")
        self.b_next.setObjectName("primary")
        self.b_next.setToolTip("Sonraki adım")
        self.b_prev.clicked.connect(lambda: self.steps.setCurrentRow(max(0, self.stack.currentIndex() - 1)))
        self.b_next.clicked.connect(lambda: self.steps.setCurrentRow(
            min(len(STEPS) - 1, self.stack.currentIndex() + 1)))
        nav.addWidget(self.hint, 1)
        nav.addWidget(self.b_prev)
        nav.addWidget(self.b_next)
        self.root.addLayout(nav)
        self.steps.setCurrentRow(0)

    # ------------------------------------------------------------------ 0 hazırlık
    def _page_prep(self) -> QWidget:
        w, v = self._wrap()
        c = Card("Ölçüme başlamadan önce")
        t = QPlainTextEdit(PREP)
        t.setReadOnly(True)
        t.setMinimumHeight(300)
        c.body.addWidget(t)
        self.prep_state = label("", "dim", wrap=True)
        c.body.addWidget(self.prep_state)
        v.addWidget(c)
        v.addStretch(1)
        return w

    # -------------------------------------------------------------- 1 redüktör oranı
    def _page_ratio(self) -> QWidget:
        w, v = self._wrap()
        c = Card("Redüktör oranı")
        c.body.addWidget(label(
            "Bir ekseni bilinen bir açı kadar çevirin, çıkışı açıölçerle ölçüp girin. "
            f"Varsayılan oran {GEAR_RATIO:g}:1. Çıkış komuttan az dönüyorsa gerçek oran daha büyüktür.",
            "faint", wrap=True))
        g = QGridLayout()
        g.addWidget(label("Eksen", "dim"), 0, 0)
        self.r_joint = QComboBox()
        self.r_joint.addItems([f"{j.key} {j.name}" for j in JOINTS])
        g.addWidget(self.r_joint, 0, 1)
        g.addWidget(label("Komut açısı", "dim"), 1, 0)
        self.r_cmd = _spin(-180, 180, 1, " °", 90.0, 5.0)
        g.addWidget(self.r_cmd, 1, 1)
        b_go = QPushButton("Bu açı kadar çevir (MoveJ)")
        b_go.setIcon(icons.icon("target", theme.TEXT_DIM))
        b_go.clicked.connect(self._ratio_move)
        self._move_btns.append(b_go)
        g.addWidget(b_go, 1, 2)
        g.addWidget(label("Ölçülen çıkış açısı", "dim"), 2, 0)
        self.r_meas = _spin(-180, 180, 2, " °", 90.0, 1.0)
        g.addWidget(self.r_meas, 2, 1)
        b_calc = QPushButton("Hesapla ve kaydet")
        b_calc.setObjectName("primary")
        b_calc.clicked.connect(self._ratio_calc)
        g.addWidget(b_calc, 2, 2)
        c.body.addLayout(g)
        self.r_out = label("Henüz ölçüm yok.", "mono", wrap=True)
        c.body.addWidget(self.r_out)
        c.body.addWidget(label(
            "Oran kodda sabittir: sapma bulunursa `firmware/src/config.h` (`GEAR_RATIO`) ve "
            "`hmi/robot_hmi/config.py` (`GEAR_RATIO`) birlikte güncellenir. Sihirbaz bu değeri "
            "rapora yazar, kodu kendisi değiştirmez.", "faint", wrap=True))
        v.addWidget(c)
        v.addStretch(1)
        return w

    def _ratio_move(self):
        i = self.r_joint.currentIndex()
        target = list(self._angles)
        target[i] = target[i] + self.r_cmd.value()
        self.ctx.report(self.ctx.ctl.move_j(target),
                        f"{JOINTS[i].key} {self.r_cmd.value():+.1f}° çevriliyor; durunca çıkışı ölçün")

    def _ratio_calc(self):
        i = self.r_joint.currentIndex()
        try:
            res = ratio_from_turn(self.r_cmd.value(), self.r_meas.value(), GEAR_RATIO, JOINTS[i].key)
        except ValueError as e:
            self.ctx.notify("warn", str(e))
            return
        self.cal.ratios[JOINTS[i].key] = res
        self.r_out.setText("\n".join(
            f"{k}: ölçülen {r.measured:.3f}:1  (sapma {r.error_pct:+.2f}%)  {r.note}"
            for k, r in self.cal.ratios.items()))
        self.ctx.notify("ok" if res.ok else "warn", f"{JOINTS[i].key} oranı {res.measured:.3f}:1 ({res.note})")
        self._refresh_summary()

    # --------------------------------------------------------------- 2 eklem limiti
    def _page_limits(self) -> QWidget:
        w, v = self._wrap()
        c = Card("Eklem limitleri")
        c.body.addWidget(label(
            "Her ekseni %10 hızda mekanik sınıra yaklaştırın ve o noktada ilgili butona basın. "
            f"Yazılım limiti sınırdan {LIMIT_MARGIN_DEG:g}° içeride önerilir.", "faint", wrap=True))
        g = QGridLayout()
        for c0, t in enumerate(("Eksen", "Şu an", "Alt sınır", "Üst sınır", "Önerilen limit")):
            g.addWidget(label(t, "faint"), 0, c0)
        self.lim_now, self.lim_out = [], []
        for r, j in enumerate(JOINTS, start=1):
            g.addWidget(label(f"{j.key} {j.name}", "dim"), r, 0)
            now = label("—", "mono")
            g.addWidget(now, r, 1)
            self.lim_now.append(now)
            for col, which in ((2, "min"), (3, "max")):
                b = QPushButton("Buradayı kaydet")
                b.clicked.connect(lambda _=False, i=r - 1, wh=which: self._limit_capture(i, wh))
                g.addWidget(b, r, col)
            out = label("—", "mono", wrap=True)
            g.addWidget(out, r, 4)
            self.lim_out.append(out)
        c.body.addLayout(g)
        b_clear = QPushButton("Ölçümleri sil")
        b_clear.setIcon(icons.icon("trash", theme.TEXT_DIM))
        b_clear.clicked.connect(self._limits_clear_asked)
        c.body.addWidget(b_clear, 0, Qt.AlignLeft)
        c.body.addWidget(label(
            "Limitler de kodda sabittir (`MIN_DEG` / `MAX_DEG` ve `config.py` içindeki `JOINTS`); "
            "sihirbaz bunları rapora yazar. Kaynak güncellenmeden yazılım eski limitleri uygular.",
            "faint", wrap=True))
        v.addWidget(c)
        v.addStretch(1)
        return w

    def _limit_capture(self, idx: int, which: str):
        if not self._ready:
            self.ctx.notify("warn", "Ölçüm için bağlantı, motor ve referans gerekir")
            return
        key = JOINTS[idx].key
        prev = self.cal.limits.get(key)
        lo = prev.reached_min if prev else None
        hi = prev.reached_max if prev else None
        angle = self._angles[idx]
        if which == "min":
            lo = angle
        else:
            hi = angle
        try:
            res = limits_from_probe(lo, hi, key)
        except ValueError as e:
            self.ctx.notify("warn", f"{key}: {e}")
            return
        self.cal.limits[key] = res
        self.lim_out[idx].setText(limit_delta(res, idx) or "—")
        self.ctx.notify("ok", f"{key} {'alt' if which == 'min' else 'üst'} sınır {angle:+.2f}° kaydedildi")
        self._refresh_summary()

    def _limits_clear_asked(self):
        if self.cal.limits and not self.ctx.confirm(
                "Limit ölçümlerini sil", "Kaydedilen eklem limiti ölçümleri silinsin mi?", "Sil", danger=True):
            return
        self._limits_clear()

    def _limits_clear(self):
        self.cal.limits.clear()
        for out in self.lim_out:
            out.setText("—")
        self._refresh_summary()

    # ------------------------------------------------------------ 3 l3 / yanal ofset
    def _page_lengths(self) -> QWidget:
        w, v = self._wrap()
        c = Card("l3 (J3 → J4 servo üstü) ve yanal ofset")
        c.body.addWidget(label(
            "Kolu dik duruşa getirin (0° / 0° / 0°). Dik duruşta uç yüksekliği h1 + l2 + l3'tür, "
            "yana kaçıklık ise doğrudan yanal ofsettir. Yükseklik tabanın oturduğu yüzeyden ölçülür.",
            "faint", wrap=True))
        g = QGridLayout()
        g.addWidget(label("Uç yüksekliği (dik duruşta)", "dim"), 0, 0)
        self.len_h = _spin(0, 3000, 1, " mm", 599.0, 5.0)
        g.addWidget(self.len_h, 0, 1)
        self.len_l3 = label("—", "mono")
        g.addWidget(self.len_l3, 0, 2)
        g.addWidget(label("Ucun yana kaçıklığı (+ sol)", "dim"), 1, 0)
        self.len_lat = _spin(-300, 300, 1, " mm", 0.0, 1.0)
        g.addWidget(self.len_lat, 1, 1)
        b_up = QPushButton("Dik duruşa git (MoveJ 0 0 0)")
        b_up.clicked.connect(lambda: self.ctx.report(self.ctx.ctl.move_j([0.0] * len(JOINTS)),
                                                     "Dik duruşa gidiyor"))
        self._move_btns.append(b_up)
        g.addWidget(b_up, 1, 2)
        c.body.addLayout(g)
        row = QHBoxLayout()
        b_prev = QPushButton("Hesapla (önizleme)")
        b_prev.clicked.connect(self._lengths_preview)
        b_apply = QPushButton("Ayara yaz ve uygula")
        b_apply.setToolTip("robot_config.json içindeki l3 ve yanal ofseti günceller")
        b_apply.setObjectName("primary")
        b_apply.setIcon(icons.icon("save", theme.TEXT))
        b_apply.clicked.connect(self._lengths_apply)
        self._model_btns = [(b_apply, b_apply.toolTip())]
        self._model_busy = None
        row.addWidget(b_prev)
        row.addStretch(1)
        row.addWidget(b_apply)
        c.body.addLayout(row)
        self.len_out = label("", "dim", wrap=True)
        c.body.addWidget(self.len_out)
        v.addWidget(c)
        v.addStretch(1)
        return w

    def _lengths_values(self):
        m = self.ctx.ctl.model
        return l3_from_upright(self.len_h.value(), m), lateral_from_upright(self.len_lat.value(), m)

    def _lengths_preview(self):
        try:
            l3, lat = self._lengths_values()
        except ValueError as e:
            self.ctx.notify("warn", str(e))
            return
        m = self.ctx.ctl.model
        self.len_l3.setText(f"l3 = {l3:.1f} mm")
        self.len_out.setText(f"l3: {m.l3:.1f} → {l3:.1f} mm   ·   yanal ofset: {m.lateral:.1f} → {lat:.1f} mm. "
                             "Uygulamak için 'Ayara yaz ve uygula'.")

    def _model_locked(self) -> bool:
        if self.ctx.ctl.runner.active:
            self.ctx.notify("warn", MODEL_BUSY_TIP)
            return True
        return False

    def _lengths_apply(self):
        if self._model_locked() or not self.ctx.require_engineer("kalibrasyonu ayara yazmak"):
            return
        if not self.ctx.confirm("Ayara yaz",
                                "Ölçülen l3 ve yanal ofset kinematik modele yazılacak; "
                                "kayıtlı Kartezyen hedefler bu modelle yeniden yorumlanır. Devam?",
                                "Yaz ve uygula"):
            return
        try:
            l3, lat = self._lengths_values()
        except ValueError as e:
            self.ctx.notify("warn", str(e))
            return
        m = replace(self.ctx.ctl.model, l3=l3, lateral=lat)
        try:
            save_model(m, source="Kalibrasyon")
        except OSError as e:
            self.ctx.notify("error", f"Ayar kaydedilemedi: {e}")
            return
        self.cal.lengths.update({"l3": l3, "lateral": lat})
        self.model_changed.emit(m)
        self._lengths_preview()
        self.ctx.notify("ok", f"l3 = {l3:.1f} mm, yanal ofset = {lat:.1f} mm kaydedildi ve uygulandı")
        self._refresh_summary()

    # ------------------------------------------------------------- 4 çok noktalı uyum
    def _page_fit(self) -> QWidget:
        w, v = self._wrap()
        c = Card("Çok noktalı uyum")
        c.body.addWidget(label(
            "Kolu birbirinden farklı 6–10 poza götürün; her pozda ucun gerçek X / Y / Z'sini ölçüp "
            "ekleyin (taban ekseni orijin, kol ileri bakarken +X, sol +Y, yukarı +Z). Sihirbaz "
            "h1, l2, l3 ve yanal ofseti bu noktalara en küçük hatayla oturtur.", "faint", wrap=True))
        g = QGridLayout()
        self.fit_xyz = []
        for i, name in enumerate(("X", "Y", "Z")):
            g.addWidget(label(f"Ölçülen {name}", "dim"), 0, i * 2)
            sp = _spin(-2000, 2000, 1, " mm", 0.0, 5.0)
            g.addWidget(sp, 0, i * 2 + 1)
            self.fit_xyz.append(sp)
        b_add = QPushButton("Mevcut pozu ekle")
        b_add.setIcon(icons.icon("plus", theme.TEXT_DIM))
        b_add.clicked.connect(self._fit_add)
        g.addWidget(b_add, 0, 6)
        c.body.addLayout(g)
        self.fit_table = QTableWidget(0, 8)
        self.fit_table.setHorizontalHeaderLabels(["J1", "J2", "J3", "X", "Y", "Z", "MODEL HATASI", ""])
        self.fit_table.verticalHeader().setVisible(False)
        self.fit_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.fit_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.fit_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.fit_table.setMinimumHeight(220)
        self.fit_table.verticalHeader().setDefaultSectionSize(26)
        self.fit_table.setAlternatingRowColors(True)
        self.fit_table.setShowGrid(False)
        c.body.addWidget(self.fit_table, 1)
        row = QHBoxLayout()
        b_del = QPushButton("Seçili satırı sil")
        b_del.setIcon(icons.icon("trash", theme.TEXT_DIM))
        b_del.clicked.connect(self._fit_del)
        b_run = QPushButton("Uyumu hesapla")
        b_run.clicked.connect(self._fit_run)
        b_apply = QPushButton("Uyumu ayara yaz")
        b_apply.setObjectName("primary")
        b_apply.clicked.connect(self._fit_apply)
        self._model_btns.append((b_apply, b_apply.toolTip()))
        row.addWidget(b_del)
        row.addStretch(1)
        row.addWidget(b_run)
        row.addWidget(b_apply)
        c.body.addLayout(row)
        self.fit_out = label("En az 2 nokta gerekir (4 parametre için 6–10 nokta önerilir).", "dim", wrap=True)
        # sonuç halkası (v1.13): hatanın ne kadar azaldığını akarak gösterir; iyileşme yoksa turuncu
        self.fit_ring = addons.ProgressRing(size=28, stroke=4)
        self.fit_ring.setRange(0, 100)
        self.fit_ring.setToolTip("Hata ne kadar azaldı (RMS)")
        self.fit_ring.setAccessibleName("Uyum iyileşmesi")
        self.fit_ring.hide()
        fr = QHBoxLayout()
        fr.addWidget(self.fit_ring, 0, Qt.AlignTop)
        fr.addWidget(self.fit_out, 1)
        c.body.addLayout(fr)
        v.addWidget(c)
        v.addStretch(1)
        return w

    def _fit_add(self):
        if not self._ready:
            self.ctx.notify("warn", "Ölçüm için bağlantı, motor ve referans gerekir")
            return
        self.cal.samples.append(Sample(tuple(self._angles), tuple(sp.value() for sp in self.fit_xyz)))
        self._fit_table_fill()
        self.ctx.notify("ok", f"{len(self.cal.samples)}. nokta eklendi")
        self._refresh_summary()

    def _fit_del(self):
        r = self.fit_table.currentRow()
        if 0 <= r < len(self.cal.samples):
            self.cal.samples.pop(r)
            self.cal.fit = None
            self._fit_table_fill()
            self._refresh_summary()

    def _fit_table_fill(self):
        m = self.cal.fit.model if self.cal.fit else self.ctx.ctl.model
        errs = point_errors(m, self.cal.samples) if self.cal.samples else []
        self.fit_table.setRowCount(len(self.cal.samples))
        for r, s in enumerate(self.cal.samples):
            vals = [f"{a:+.2f}" for a in s.joints_deg] + [f"{a:+.1f}" for a in s.xyz_mm]
            vals.append(f"{errs[r]:.2f} mm")
            vals.append(s.label)
            for c0, t in enumerate(vals):
                self.fit_table.setItem(r, c0, QTableWidgetItem(t))

    def _fit_run(self):
        try:
            before = self.ctx.ctl.model
            fit = fit_model(before, self.cal.samples, FIT_PARAMS)
        except ValueError as e:
            self.ctx.notify("warn", str(e))
            return
        self.cal.fit, self.cal.fit_before = fit, before
        self._fit_table_fill()
        changes = ", ".join(f"{p}: {getattr(before, p):.1f} → {getattr(fit.model, p):.1f} mm"
                            for p in fit.params)
        self.fit_out.setText(f"{fit.note}; en büyük nokta hatası {fit.after_max:.2f} mm.\n{changes}")
        gain = 0.0 if fit.before_rms <= 1e-9 else max(0.0, 1.0 - fit.after_rms / fit.before_rms)
        self.fit_ring.show()
        self.fit_ring.setPaused(not fit.improved)              # iyileşme yoksa turuncu
        self.fit_ring.setValue(0)
        self.fit_ring.setValue(int(round(100 * gain)))
        self.fit_ring.setToolTip(f"RMS hata {fit.before_rms:.2f} → {fit.after_rms:.2f} mm (%{100 * gain:.0f} azaldı)")
        self.ctx.notify("ok" if fit.improved else "warn", fit.note)

    def _fit_apply(self):
        if self._model_locked() or not self.ctx.require_engineer("kalibrasyonu ayara yazmak"):
            return
        if not self.cal.fit:
            self.ctx.notify("warn", "Önce 'Uyumu hesapla'")
            return
        if not self.cal.fit.improved and not self.ctx.confirm(
                "Uyum iyileşmedi", "Hata azalmadı. Yine de ayara yazılsın mı?", "Yaz"):
            return
        m = self.cal.fit.model
        try:
            save_model(m, source="Kalibrasyon")
        except OSError as e:
            self.ctx.notify("error", f"Ayar kaydedilemedi: {e}")
            return
        self.cal.lengths.update({p: getattr(m, p) for p in self.cal.fit.params})
        self.model_changed.emit(m)
        self.ctx.notify("ok", f"Uyum uygulandı (RMS {self.cal.fit.after_rms:.2f} mm)")
        self._refresh_summary()

    # ------------------------------------------------------------------- 5 özet
    def _page_summary(self) -> QWidget:
        w, v = self._wrap()
        c = Card("Özet")
        self.sum_text = QPlainTextEdit()
        self.sum_text.setReadOnly(True)
        self.sum_text.setMinimumHeight(260)
        c.body.addWidget(self.sum_text)
        row = QHBoxLayout()
        b_json = QPushButton("calibration.json kaydet")
        b_json.setIcon(icons.icon("save", theme.TEXT_DIM))
        b_json.clicked.connect(self._save_json)
        b_rep = QPushButton("Markdown rapor kaydet")
        b_rep.setObjectName("primary")
        b_rep.setIcon(icons.icon("file", theme.TEXT))
        b_rep.clicked.connect(self._save_md)
        b_reset = QPushButton("Ölçümleri sıfırla")
        b_reset.setIcon(icons.icon("trash", theme.TEXT_DIM))
        b_reset.clicked.connect(self._reset)
        row.addWidget(b_reset)
        row.addStretch(1)
        row.addWidget(b_json)
        row.addWidget(b_rep)
        c.body.addLayout(row)
        self.sum_path = label("", "faint", wrap=True)
        c.body.addWidget(self.sum_path)
        v.addWidget(c)
        v.addStretch(1)
        return w

    def summary_text(self) -> str:
        m = self.ctx.ctl.model
        lines = []
        if self.cal.ratios:
            lines.append("Redüktör oranı")
            lines += [f"  {k}: {r.measured:.3f}:1 (varsayılan {r.assumed:g}, sapma {r.error_pct:+.2f}%)"
                      f"{'' if r.ok else '  ← kaynakta güncellenmeli'}"
                      for k, r in self.cal.ratios.items()]
        if self.cal.limits:
            lines.append("Eklem limitleri (önerilen, pay düşülmüş)")
            for i, j in enumerate(JOINTS):
                r = self.cal.limits.get(j.key)
                if r:
                    lo = "—" if r.safe_min is None else f"{r.safe_min:+.1f}°"
                    hi = "—" if r.safe_max is None else f"{r.safe_max:+.1f}°"
                    lines.append(f"  {j.key}: {lo} … {hi}   (kodda {j.min_deg:+.0f}…{j.max_deg:+.0f}°)")
        if self.cal.lengths:
            lines.append("Ayara yazılan uzunluklar")
            lines += [f"  {k} = {v:.1f} mm" for k, v in self.cal.lengths.items()]
        if self.cal.samples:
            err = rms(self.cal.fit.model if self.cal.fit else m, self.cal.samples)
            lines.append(f"Ölçülen nokta: {len(self.cal.samples)} · model hatası (RMS) {err:.2f} mm")
        if self.cal.fit:
            lines.append(f"Uyum: {self.cal.fit.note}")
        if not lines:
            return ("Henüz ölçüm yok. 2–5. adımlardan en az birini tamamlayın.\n\n"
                    "Her adım bağımsızdır; eksik bırakılan adım rapora da yazılmaz.")
        lines.append("")
        lines.append(f"Şu anki model: h1 {m.h1:.1f} · l2 {m.l2:.1f} · l3 {m.l3:.1f} · "
                     f"yanal {m.lateral:.1f} mm")
        lines.append("Redüktör oranı ve eklem limitleri kodda sabittir: rapordaki değerleri "
                     "firmware/src/config.h ve hmi/robot_hmi/config.py içine işlemek gerekir.")
        return "\n".join(lines)

    def _refresh_summary(self):
        if hasattr(self, "sum_text"):
            self.sum_text.setPlainText(self.summary_text())

    def _save_json(self) -> str:
        path = os.path.join(data_dir(), CAL_FILE)
        try:
            atomic_write_text(path, json.dumps(self.cal.as_dict(), indent=2, ensure_ascii=False))
        except OSError as e:
            self.ctx.notify("error", f"Kaydedilemedi: {e}")
            return ""
        self.sum_path.setText(path)
        self.ctx.notify("ok", f"Kalibrasyon kaydedildi: {CAL_FILE}")
        return path

    def _save_md(self) -> str:
        text = build_report(self.ctx.ctl.model, self.ctx.events.history(), self.ctx.store.snapshot(),
                            cal=self.cal, title="Robot Kol kalibrasyon raporu")
        try:
            path = save_report(text, prefix="kalibrasyon")
        except OSError as e:
            self.ctx.notify("error", f"Rapor yazılamadı: {e}")
            return ""
        self.sum_path.setText(path)
        self.ctx.notify("ok", f"Rapor kaydedildi: {os.path.basename(path)}")
        return path

    def _reset(self):
        if not self.cal.empty and not self.ctx.confirm("Ölçümleri sıfırla",
                                                       "Toplanan tüm kalibrasyon ölçümleri silinsin mi?",
                                                       "Sil", danger=True):
            return
        self.cal = CalibrationResult()
        self._limits_clear()
        self._fit_table_fill()
        self.r_out.setText("Henüz ölçüm yok.")
        self.len_out.setText("")
        self._refresh_summary()

    # ------------------------------------------------------------------- ortak
    def _wrap(self):
        w = QWidget()
        w.setObjectName("page")
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(theme.SPACE_1)
        return w, v

    def _goto(self, i: int):
        if i < 0:
            return
        changed = self.stack.currentIndex() != i
        self.stack.setCurrentIndex(i)
        if hasattr(self, "step_bar"):
            self.step_bar.setValue(int(round(100 * (i + 1) / len(STEPS))))
        if changed:
            fx.slide_in(self.stack.currentWidget())
        self.b_prev.setEnabled(i > 0)
        self.b_next.setEnabled(i < len(STEPS) - 1)
        if i == len(STEPS) - 1:
            self._refresh_summary()

    def refresh(self, s):
        busy = self.ctx.ctl.runner.active
        if busy != self._model_busy:
            self._model_busy = busy
            for b, tip in self._model_btns:
                b.setEnabled(not busy)
                b.setToolTip(MODEL_BUSY_TIP if busy else tip)
        self._angles = tuple(s.angles)
        self._ready = bool(s.connected and s.enabled and s.homed and not s.latched and not s.tlm_stale)
        for i, lb in enumerate(self.lim_now):
            lb.setText(f"{self._angles[i]:+.2f}°" if s.connected and not s.tlm_stale else "—")
        movable = self._ready and not s.moving and not busy and not self.ctx.ctl.auto
        if movable != getattr(self, "_movable", None):
            self._movable = movable
            for b in self._move_btns:
                b.setEnabled(movable)
        if not s.connected:
            txt = "Bağlı değil: ölçüm yapılamaz. MOCK ile akışı deneyebilirsiniz."
        elif s.latched:
            txt = "Kilitli alarm var: CLEAR FAULT gerekir."
        elif not s.enabled:
            txt = "Motorlar kapalı: Kontrol sayfasından açın."
        elif not s.homed:
            txt = "Referans yok: önce home alın (Kontrol sayfası)."
        else:
            txt = f"Hazır · hız %{s.speed_pct} · ölçüm için düşük hız önerilir."
        self.hint.setText(txt)
        if hasattr(self, "prep_state"):
            self.prep_state.setText(txt)

    def on_shown(self, visible: bool):
        if visible:
            self._refresh_summary()

"""Kontrol > Hedefe git > "Nesne al" sekmesi (bitirme fikir 3).

Kullanıcı nesnenin yerini (X, Y, alt yüz Z) ve ölçüsünü (genişlik, derinlik, yükseklik, dönme) girer.
Nesne 3B ikizde kutu olarak görünür; erişilemiyorsa kırmızı. Plan `grasp.plan_pick` ile kurulur:
yaklaşma, tutma ve kaldırma noktaları, ters kinematik, gripper açıklığı ve J4 açısı.

Güvenlik akışı: **Önizle** hareketi yalnız 3B ikizde oynatır (komut gitmez). **Onayla ve al** yalnız
o önizleme mevcut pozdan yapılmışsa açılır; onay penceresinden sonra plan sıradan bir program olarak
`ProgramRunner`'a verilir, yani her adım Safety Gate'ten geçer ve STOP / E-STOP her an keser.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QGridLayout, QPushButton, QWidget

from ...grasp import PickObject, PickPlan, pick_preview, plan_pick, summary
from .. import icons, theme
from ..widgets import label, set_role

POSE_TOL_DEG = 0.5           # önizlemeden sonra kol bundan fazla oynadıysa yeniden önizleme gerekir

# (anahtar, başlık, alt, üst, varsayılan, adım, ipucu)
FIELDS = (
    ("x", "X  (ileri+)", -900, 900, 350, 5, "Nesne taban izinin merkezi"),
    ("y", "Y  (sol+)", -900, 900, 0, 5, "Nesne taban izinin merkezi"),
    ("z", "Z  alt yüz", -200, 600, 0, 5, "Nesnenin durduğu yüzeyin yüksekliği (0 = robot tabanının alt yüzü)"),
    ("width", "Genişlik", 2, 600, 30, 1, "Nesnenin kendi X ekseni boyunca"),
    ("depth", "Derinlik", 2, 600, 30, 1, "Nesnenin kendi Y ekseni boyunca"),
    ("height", "Yükseklik", 2, 600, 50, 1, ""),
    ("yaw", "Dönme", -180, 180, 0, 5, "Nesnenin Z ekseni etrafında dönmesi (°)"),
)


class PickTab(QWidget):
    def __init__(self, ctx, viewer):
        super().__init__()
        self.ctx = ctx
        self.viewer = viewer
        self.plan: Optional[PickPlan] = None
        self._plan_q: Optional[tuple] = None          # planın başladığı kol duruşu
        self._previewed: Optional[tuple] = None       # (nesne, duruş, plan adımları): önizlenen plan
        self._active = False                          # sekme görünür mü
        self._own_preview = False                     # 3B'deki önizlemeyi bu sekme mi başlattı

        g = QGridLayout(self)
        g.setContentsMargins(0, theme.SPACE_2, 0, 0)
        g.setHorizontalSpacing(theme.SPACE_2)
        g.setVerticalSpacing(theme.SPACE_1)
        self.spins = {}
        for col, (key, cap, lo, hi, val, step, tip) in enumerate(FIELDS):
            c = label(cap, "dim")
            c.setToolTip(tip)
            g.addWidget(c, 0, col)
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(0)
            sp.setSuffix(" °" if key == "yaw" else " mm")
            sp.setSingleStep(step)
            sp.setValue(val)
            sp.setKeyboardTracking(False)
            sp.setMinimumWidth(74)
            sp.setToolTip(tip)
            sp.setAccessibleName(cap)
            sp.valueChanged.connect(lambda _: self._timer.start())
            self.spins[key] = sp
            g.addWidget(sp, 1, col)
            g.setColumnStretch(col, 1)
        n = len(FIELDS)
        self.chk_j4 = QCheckBox("Bileği (J4) nesneye hizala")
        self.chk_j4.setChecked(True)
        self.chk_j4.setToolTip("Çeneler nesnenin dar kenarı boyunca kapansın diye J4 önceden çevrilir")
        self.chk_j4.toggled.connect(lambda _: self._timer.start())
        g.addWidget(self.chk_j4, 2, 0, 1, 3)
        self.btn_preview = QPushButton("Önizle")
        self.btn_preview.setIcon(icons.icon("play", theme.TEXT_DIM))
        self.btn_preview.setToolTip("Hareketi yalnız 3B ikizde oynat (kola komut gitmez)")
        self.btn_preview.clicked.connect(self._toggle_preview)
        self.btn_go = QPushButton("Onayla ve al")
        self.btn_go.setObjectName("primary")
        self.btn_go.setIcon(icons.icon("play", theme.TEXT))
        self.btn_go.clicked.connect(self._go)
        g.addWidget(self.btn_preview, 2, n - 2)
        g.addWidget(self.btn_go, 2, n - 1)
        self.lbl = label("", "faint", wrap=True)
        g.addWidget(self.lbl, 3, 0, 1, n)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.replan)

    # ---- veri ----
    def obj(self) -> PickObject:
        v = {k: sp.value() for k, sp in self.spins.items()}
        return PickObject(v["x"], v["y"], v["z"], v["width"], v["depth"], v["height"], v["yaw"])

    def _start_pose(self, s) -> tuple:
        return tuple(s.angles) if (s.connected and s.homed) else tuple(self.ctx.ctl.model.home)

    def replan(self):
        s = self.ctx.store.snapshot()
        q = self._start_pose(s)
        m = self.ctx.ctl.model
        lim = getattr(self.ctx.ctl, "j4_limits", None)
        kw = {"j4_limits": lim} if lim else {}
        self.plan = plan_pick(m, self.obj(), q, use_j4=self.chk_j4.isChecked(), speed_pct=s.speed_pct, **kw)
        self._plan_q = q
        if self._previewed is not None and not self._same_as_preview(self.plan, q):
            self._stop_preview()
        self._show()
        self._note(s)

    def _same_as_preview(self, plan: PickPlan, q) -> bool:
        if self._previewed is None or not plan.ok:
            return False
        obj, q0, steps = self._previewed
        if obj != plan.obj or not _close(q0, q):
            return False
        return len(steps) == len(plan.steps) and all(
            a.type == b.type and _close(a.angles or (), b.angles or ()) and abs(a.grip - b.grip) < 0.5
            and abs(a.j4 - b.j4) < 0.5 for a, b in zip(steps, plan.steps))

    # ---- 3B ----
    def set_active(self, on: bool):
        """Sekme görünür olunca nesne ve plan 3B'de çizilir; ayrılınca kaldırılır."""
        self._active = bool(on)
        if on:
            self.replan()
        else:
            self._stop_preview()
            self.viewer.set_objects([])

    def _show(self):
        if not self._active:
            return
        p = self.plan
        if p is None:
            return
        self.viewer.set_objects([(p.obj, p.reachable and p.ok)])
        if self.viewer.preview_active:
            return
        pt = p.grasp_xyz if p.grasp_xyz is not None else p.obj.center
        self.viewer.set_target_point(pt, p.ok)
        self.viewer.set_ghost(p.grasp if p.ok else None)
        self.viewer.set_path(None)

    def _toggle_preview(self):
        if self._own_preview and self.viewer.preview_active:
            self._stop_preview()
            self._show()
            return
        self.replan()
        p = self.plan
        if p is None or not p.ok:
            self.ctx.notify("warn", f"Nesne al: {p.reason if p else 'plan yok'}")
            return
        s = self.ctx.store.snapshot()
        pv = pick_preview(self.ctx.ctl.model, p, self._plan_q, s.speed_pct,
                          grip_now=s.gripper if s.has_gripper else None, j4_now=s.j4 if s.has_j4 else None)
        hits = pv.tcp[list(pv.hits)] if pv.hits else None
        tracks = dict(grip=pv.grip, j4=pv.j4 if self.chk_j4.isChecked() else None, attached=pv.attached)
        if not self.viewer.start_preview(pv.points, pv.dt_ms, pv.tcp, hits, loop=True, tracks=tracks):
            self.ctx.notify("warn", "Nesne al: önizlenecek hareket yok")
            return
        self._own_preview = True
        self._previewed = (p.obj, self._plan_q, tuple(p.steps))
        self.btn_preview.setText("Önizlemeyi kapat")
        msg = f"Nesne al önizlemesi: ~{pv.duration:.0f} sn (hız %{s.speed_pct}), komut gönderilmedi"
        if pv.hits:
            msg += f", {len(pv.hits)} noktada çarpışma"
        self.ctx.notify("error" if pv.hits else "ok", msg)
        for w in p.warnings:
            self.ctx.notify("warn", f"Nesne al: {w}")
        if pv.hits:
            self._previewed = None                    # çarpışan plan onaylanamaz

    def _stop_preview(self):
        if self._own_preview and self.viewer.preview_active:
            self.viewer.stop_preview(clear_path=True)
        self._own_preview = False
        self._previewed = None
        self.btn_preview.setText("Önizle")

    # ---- gönderme ----
    def can_go(self, s) -> str:
        """Onayla ve al için eksik koşul ('' = hazır)."""
        if self.ctx.ctl.runner.active:
            return "Program çalışıyor"
        p = self.plan
        if p is None or not p.ok:
            return p.reason if p else "Plan yok"
        if not (s.connected and s.homed):
            return "Kol bağlı ve referanslı olmalı (önizleme yine çalışır)"
        chk = self.ctx.ctl.validator.check_move(s, s.angles)
        if not chk.ok:
            return chk.reason
        if not s.has_gripper:
            return "Cihazda gripper yok (Bilek ve gripper profilini yükleyin)"
        if self.chk_j4.isChecked() and not s.has_j4:
            return "Cihazda J4 yok: bilek hizalamasını kapatın ya da Bilek ve gripper profilini yükleyin"
        if self._previewed is None or not self._same_as_preview(p, tuple(s.angles)):
            return "Önce mevcut pozdan Önizle"
        return ""

    def _go(self):
        s = self.ctx.store.snapshot()
        self.replan()
        why = self.can_go(s)
        if why:
            self.ctx.notify("warn", f"Nesne al başlatılamaz: {why}")
            return
        p = self.plan
        text = (f"{summary(p)}\n\nSıra: gripper aç" + (", bileği çevir" if self.chk_j4.isChecked() else "") +
                f", nesnenin {p.approach_xyz[2] - p.obj.top:.0f} mm üstüne git, in, tut, "
                f"{p.lift_xyz[2] - p.grasp_xyz[2]:.0f} mm kaldır.\nHız %{s.speed_pct}. STOP ve E-STOP her an keser.")
        if p.warnings:
            text += "\n\nUyarı: " + "; ".join(p.warnings)
        if not self.ctx.confirm("Nesneyi al", text, "Onayla ve al", danger=bool(p.warnings)):
            return
        self._stop_preview()
        err = self.ctx.ctl.runner.start(p.program(), "once")
        if err:
            self.ctx.notify("warn", f"Nesne al başlatılamaz: {err}")
        else:
            self.ctx.notify("info", "Nesne al başladı")

    # ---- yenileme ----
    def _note(self, s):
        p = self.plan
        if p is None:
            return
        if not p.ok:
            txt, role = f"⚠ {p.reason}", "warntext"
        else:
            txt, role = summary(p), "faint"
            if p.warnings:
                txt += "\n⚠ " + "; ".join(p.warnings)
                role = "warntext"
            why = self.can_go(s)
            if why and why != "Program çalışıyor":
                txt += f"\nGöndermek için: {why}"
        if self.lbl.text() != txt:
            self.lbl.setText(txt)
        set_role(self.lbl, role)

    def refresh(self, s):
        if not self._active:
            return
        busy = self.ctx.ctl.runner.active
        if self._own_preview and not self.viewer.preview_active:      # başka biri durdurdu
            self._own_preview = False
            self.btn_preview.setText("Önizle")
        if busy and self._own_preview:
            self._stop_preview()
        q = self._start_pose(s)
        if not busy and not s.moving and self._plan_q is not None and not _close(q, self._plan_q):
            self._timer.start()                         # kol oynadı: plan yeni pozdan kurulur
        why = self.can_go(s)
        self.btn_go.setEnabled(not why)
        self.btn_go.setToolTip("Planı onaylayıp kola gönder" if not why else why)
        self.btn_preview.setEnabled(self.viewer.preview_active or (self.plan is not None and self.plan.ok))
        self._note(s)


def _close(a, b, tol: float = POSE_TOL_DEG) -> bool:
    a, b = np.asarray(a, float), np.asarray(b, float)
    return a.shape == b.shape and bool(np.all(np.abs(a - b) <= tol))

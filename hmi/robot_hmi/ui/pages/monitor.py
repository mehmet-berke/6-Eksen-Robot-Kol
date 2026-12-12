"""İzleme sayfası: canlı eklem açıları grafiği, TCP, CSV oturum kaydı."""
from __future__ import annotations

import os
import time

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QPushButton

from ...config import JOINTS, data_dir
from .. import icons, theme
from ..widgets import Card, label, set_css
from .base import Ctx, Page

WINDOWS = ((10, "10 sn"), (30, "30 sn"))


class MonitorPage(Page):
    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        h = self.header("İzleme", "Telemetri: eklem açıları (derece) ve uç nokta konumu.")
        self.win = QComboBox()
        for _, t in WINDOWS:
            self.win.addItem(t)
        h.addWidget(label("Pencere", "dim"))
        h.addWidget(self.win)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.vals = []
        for col, j in zip(theme.SERIES, JOINTS):
            c = Card(f"{j.key} · {j.name}")
            c.title.setStyleSheet(f"color:{col};")
            v = label("—", "readout")
            c.body.addWidget(v)
            self.vals.append(v)
            stats.addWidget(c, 1)
        tc = Card("TCP (mm)")
        self.tcp = label("—", "readout_sm")
        tc.body.addWidget(self.tcp)
        stats.addWidget(tc, 2)
        self.root.addLayout(stats)

        g = Card("Eklem açıları")
        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget(background=theme.BG2)
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        for ax in ("left", "bottom"):
            self.plot.getAxis(ax).setTextPen(theme.TEXT_DIM)
            self.plot.getAxis(ax).setPen(theme.BORDER_HI)
        self.plot.setLabel("left", "derece", color=theme.TEXT_DIM)
        self.plot.setLabel("bottom", "saniye", color=theme.TEXT_DIM)
        self.plot.setMouseEnabled(False, False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        leg = self.plot.addLegend(offset=(10, 8), labelTextColor=theme.TEXT_DIM)
        leg.setBrush(pg.mkBrush(28, 32, 38, 200))
        self.curves = [self.plot.plot(pen=pg.mkPen(col, width=2), name=f"{j.key} {j.name}")
                       for col, j in zip(theme.SERIES, JOINTS)]
        g.body.addWidget(self.plot, 1)
        self.root.addWidget(g, 1)

        rec = Card("Oturum kaydı (CSV)")
        rl = QGridLayout()
        self.b_rec = QPushButton("Kaydı başlat")
        self.b_rec.setIcon(icons.icon("record", theme.ALARM))
        self.b_rec.setFocusPolicy(Qt.NoFocus)
        self.b_rec.clicked.connect(self._toggle_rec)
        self.b_open = QPushButton("Klasörü aç")
        self.b_open.setIcon(icons.icon("folder", theme.TEXT_DIM))
        self.b_open.setFocusPolicy(Qt.NoFocus)
        self.b_open.clicked.connect(lambda: os.startfile(self._dir()) if hasattr(os, "startfile") else None)
        self.rec_lbl = label("Kayıt kapalı. Telemetri 50 Hz olarak CSV'ye yazılır (ayrı thread).", "faint", wrap=True)
        rl.addWidget(self.b_rec, 0, 0)
        rl.addWidget(self.b_open, 0, 1)
        rl.addWidget(self.rec_lbl, 0, 2)
        rl.setColumnStretch(2, 1)
        rec.body.addLayout(rl)
        self.root.addWidget(rec)
        self._plot_key = None
        self._x_secs = None

    def _dir(self):
        d = os.path.join(data_dir(), "recordings")
        os.makedirs(d, exist_ok=True)
        return d

    def _toggle_rec(self):
        r = self.ctx.ctl.recorder
        if r.active:
            path = r.stop()
            self.ctx.notify("ok", f"Kayıt kapatıldı: {os.path.basename(path)} ({r.rows} satır)")
        else:
            path = os.path.join(self._dir(), time.strftime("oturum_%Y%m%d_%H%M%S.csv"))
            try:
                r.start(path)
            except OSError as e:
                self.ctx.notify("error", f"Kayıt başlatılamadı: {e}")
                return
            self.ctx.notify("info", f"Kayıt başladı: {os.path.basename(path)}")

    def refresh(self, s):
        for v, a in zip(self.vals, s.angles):
            v.setText(f"{a:+.2f}°" if s.connected else "—")
        t = self.ctx.ctl.model.tcp(s.angles)
        self.tcp.setText(f"X {t[0]:+.0f}   Y {t[1]:+.0f}   Z {t[2]:+.0f}" if s.connected else "—")
        secs = WINDOWS[self.win.currentIndex()][0]
        data = self.ctx.ring.latest(secs * 50)
        key = (secs, len(data), float(data[-1, 0]) if len(data) else 0.0)
        if key != self._plot_key:                      # aynı veriyi yeniden çizmek bellek şişiriyor
            self._plot_key = key
            if len(data):
                x = data[:, 0] - data[-1, 0]
                for k, cur in enumerate(self.curves):
                    cur.setData(x, data[:, 1 + k])
            if secs != self._x_secs:
                self._x_secs = secs
                self.plot.setXRange(-secs, 0, padding=0.01)
        r = self.ctx.ctl.recorder
        self.b_rec.setText("Kaydı durdur" if r.active else "Kaydı başlat")
        if r.active:
            self.rec_lbl.setText(f"● Kaydediliyor: {os.path.basename(r.path)} · {r.rows} satır"
                                 + (f" · {r.dropped} düştü" if r.dropped else ""))
            set_css(self.rec_lbl, f"color:{theme.ALARM_HI};")
        else:
            set_css(self.rec_lbl, "")

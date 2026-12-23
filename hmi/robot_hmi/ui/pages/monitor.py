"""İzleme sayfası: canlı eklem açıları grafiği, TCP, CSV oturum kaydı."""
from __future__ import annotations

import os
import time

import pyqtgraph as pg
from PySide6.QtCore import QEasingCurve
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QPushButton

from ...config import IO_INPUTS, JOINTS, data_dir
from .. import icons, motion, theme
from ..widgets import Card, StatusLed, label, set_css, set_role
from .base import Ctx, Page

WINDOWS = ((10, "10 sn"), (30, "30 sn"))
# Eğriler yalnızca renkle ayrılmasın: her eklemin kendi çizgi deseni ve başlık işareti var.
DASHES = ((None, "——"), ([6, 4], "– –"), ([2, 4], "····"))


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
        stats.setSpacing(theme.SPACE_1)
        self.vals = []
        for col, j, (_, glyph) in zip(theme.SERIES, JOINTS, DASHES):
            c = Card(f"{glyph}  {j.key} · {j.name}")
            set_css(c.title, f"color:{col};")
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
        self.plot.showGrid(x=True, y=True, alpha=theme.GRID_ALPHA)
        for ax in ("left", "bottom"):
            self.plot.getAxis(ax).setTextPen(theme.TEXT)
            self.plot.getAxis(ax).setPen(theme.BORDER_STRONG)
        self.plot.setLabel("left", "derece", color=theme.TEXT_DIM)
        self.plot.setLabel("bottom", "saniye", color=theme.TEXT_DIM)
        self.plot.setMouseEnabled(False, False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        leg = self.plot.addLegend(offset=(10, 8), labelTextColor=theme.TEXT)
        leg.setBrush(pg.mkBrush(QColor(theme.CARD)))
        leg.setPen(pg.mkPen(QColor(theme.BORDER)))
        self.curves = [self.plot.plot(pen=pg.mkPen(col, width=2, dash=dash), name=f"{j.key} {j.name}")
                       for col, j, (dash, _) in zip(theme.SERIES, JOINTS, DASHES)]
        g.body.addWidget(self.plot, 1)
        self.root.addWidget(g, 1)

        rec = Card("Oturum kaydı (CSV)")
        rl = QGridLayout()
        self.b_rec = QPushButton("Kaydı başlat")
        self.b_rec.setIcon(icons.icon("record", theme.ALARM))
        self.b_rec.setToolTip("Telemetriyi CSV dosyasına yazar; Kayıt sayfasından geri oynatılır")
        self.b_rec.clicked.connect(self._toggle_rec)
        self.b_open = QPushButton("Klasörü aç")
        self.b_open.setIcon(icons.icon("folder", theme.TEXT_DIM))
        self.b_open.clicked.connect(self._open_dir)
        self.b_open.setEnabled(hasattr(os, "startfile"))
        self.b_open.setToolTip(f"{self._dir()}" if hasattr(os, "startfile")
                               else "Klasör açma yalnızca Windows'ta çalışır")
        self.rec_lbl = label("Kayıt kapalı. Telemetri 50 Hz olarak CSV'ye yazılır (ayrı thread).", "faint", wrap=True)
        # kayıt sürerken yanıp sönen kırmızı nokta ve geçen süre (v1.13)
        self.rec_dot = motion.PulseDot(10, theme.IDLE_LED)
        self.rec_time = label("", "readout_sm")
        self.rec_time.setMinimumWidth(56)
        self._rec_blink = motion.anim(self, 1000, self._blink, ease=QEasingCurve.InOutSine, loops=-1)
        self._rec_blink.setKeyValueAt(0.5, 1.0)
        self._rec_blink.setEndValue(0.0)
        self._rec_t0 = None
        rl.addWidget(self.b_rec, 0, 0)
        rl.addWidget(self.b_open, 0, 1)
        rl.addWidget(self.rec_dot, 0, 2)
        rl.addWidget(self.rec_time, 0, 3)
        rl.addWidget(self.rec_lbl, 0, 4)
        rl.setColumnStretch(4, 1)
        rec.body.addLayout(rl)
        bottom = QHBoxLayout()
        bottom.setSpacing(theme.SPACE_1)
        bottom.addWidget(rec, 3)

        # I/O (fark analizi #11, fw0.18): dijital girişler ve fiziksel E-STOP pini, canlı
        io = self.io_card = Card("I/O · dijital girişler")
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.SPACE_2)
        self.io_leds = []
        for i, (pin, note) in enumerate(IO_INPUTS):
            led = StatusLed(f"DI{i + 1} · GPIO{pin}: —", small=True)
            led.setToolTip(f"GPIO{pin}: {note}. İç pull-up yok, sensör dış pull-up/down ile bağlanır.")
            grid.addWidget(led, i // 2, i % 2)
            self.io_leds.append(led)
        self.io_estop = StatusLed("E-STOP · GPIO34: —", small=True)
        grid.addWidget(self.io_estop, (len(IO_INPUTS) + 1) // 2, 0, 1, 2)
        io.body.addLayout(grid)
        self.io_note = label("", "faint", wrap=True)
        io.body.addWidget(self.io_note)
        bottom.addWidget(io, 2)
        self.root.addLayout(bottom)
        self._io_key = None

    def _blink(self, k: float):
        self.rec_dot.set_color(motion.mix(theme.ALARM_DK, theme.ALARM, k))
        self.rec_dot.update()

    def _open_dir(self):
        if hasattr(os, "startfile"):
            os.startfile(self._dir())          # noqa: S606  (yalnızca Windows)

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

    def refresh_io(self, s):
        """Girişler 5 Hz okunur; çıkış yok (kartta boş çıkış pini kalmadı)."""
        key = (s.connected, s.has_io, s.di, s.di_count, s.estop_pin)
        if key == self._io_key:
            return
        self._io_key = key
        known = s.connected and s.has_io and s.di is not None
        for i, (led, (pin, _)) in enumerate(zip(self.io_leds, IO_INPUTS)):
            if known and i < s.di_count:
                on = bool(s.di >> i & 1)
                led.set(theme.OK_LED if on else theme.IDLE_LED, f"DI{i + 1} · GPIO{pin}: {'1 HIGH' if on else '0 LOW'}")
            else:
                led.set(theme.IDLE_LED, f"DI{i + 1} · GPIO{pin}: —")
        if known and s.estop_pin is not None:
            self.io_estop.set(theme.ALARM if s.estop_pin else theme.OK_LED,
                              "E-STOP · GPIO34: " + ("AÇIK (basılı ya da kablo kopuk)" if s.estop_pin else "kapalı (normal)"))
        else:
            self.io_estop.set(theme.IDLE_LED, "E-STOP · GPIO34: profil kapalı" if known else "E-STOP · GPIO34: —")
        if not s.connected:
            note = "Bağlı değil."
        elif not s.has_io:
            note = "Bu firmware girişleri bildirmiyor: fw0.18 yükleyin (Ayarlar > Firmware yükleme)."
        elif s.di is None:
            note = "Girişler okunuyor…"
        else:
            note = ("Boştaki giriş rastgele okunur: dış pull-up (10 kΩ 3V3'e) ya da pull-down şart. "
                    "Çıkış yok: kartta boş çıkış pini kalmadı.")
        self.io_note.setText(note)

    def refresh(self, s):
        self.refresh_io(s)
        live = s.connected and not s.tlm_stale
        for v, a in zip(self.vals, s.angles):
            v.setText(f"{a:+.2f}°" if s.connected else "—")
            set_role(v, "readout" if live else "readout_dim")
        t = self.ctx.ctl.model.tcp(s.angles)
        self.tcp.setText(f"X {t[0]:+.0f}   Y {t[1]:+.0f}   Z {t[2]:+.0f}" if s.connected else "—")
        secs = WINDOWS[self.win.currentIndex()][0]
        data = self.ctx.ring.latest(secs * 50)
        if len(data):
            x = data[:, 0] - data[-1, 0]
            for k, cur in enumerate(self.curves):
                cur.setData(x, data[:, 1 + k])
        self.plot.setXRange(-secs, 0, padding=0.01)
        r = self.ctx.ctl.recorder
        self.b_rec.setText("Kaydı durdur" if r.active else "Kaydı başlat")
        if r.active:
            if self._rec_t0 is None:
                self._rec_t0 = time.monotonic()
                self._rec_blink.start()
            secs = int(time.monotonic() - self._rec_t0)
            self.rec_time.setText(f"{secs // 60:02d}:{secs % 60:02d}")
            self.rec_lbl.setText(f"● Kaydediliyor: {os.path.basename(r.path)} · {r.rows} satır"
                                 + (f" · {r.dropped} düştü" if r.dropped else ""))
            set_role(self.rec_lbl, "alarmtext")
        else:
            set_role(self.rec_lbl, "faint")
            if self._rec_t0 is not None:
                self._rec_t0 = None
                self._rec_blink.stop()
                self.rec_dot.set_color(theme.IDLE_LED)
                self.rec_time.setText("")

"""Kayıt sayfası: oturum kaydını oynat ve çözümle (açı, hız, ivme, tork) + 3B ikizde izle.

- Dosya okuma ve çözümleme UI thread'ini bloklamasın diye ayrı thread'de yapılır; sonuç sinyalle gelir.
- Grafik dizileri sabit boy: kayıt yüklenirken `GRAPH_POINTS` noktaya seyreltilir, oynatma sırasında
  yalnızca imleç çizgisi hareket eder (setData çağrılmaz), böylece bellek sabit kalır.
- Oynatma 3B ikizi doğrudan örneklerle sürer (yumuşatma yok): kayıtta ne varsa o görünür.
"""
from __future__ import annotations

import os
import time
from typing import Optional

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QPushButton, QSlider)

from ...config import JOINTS
from ...replay import Session, TorqueParams, list_recordings, load_csv, recordings_dir, speed_envelope
from .. import addons, icons, motion, theme
from ..viewer3d import Viewer3D
from ..widgets import Card, label
from .base import Ctx, Page

GRAPH_POINTS = 3000            # grafik başına azami nokta (sabit boy)
RATES = ((1.0, "1x"), (2.0, "2x"), (4.0, "4x"), (8.0, "8x"), (0.25, "0.25x"))
QUANTITIES = (("angle", "Açı (°)", "derece"), ("vel", "Hız (°/s)", "derece/s"),
              ("acc", "İvme (°/s²)", "derece/s²"), ("torque", "Tork (N·m)", "N·m"))


class _Loader(QObject):
    """Kaydı arka planda yükler (dosya I/O + numpy çözümleme UI thread'inde yapılmaz)."""
    done = Signal(object, str)          # (Session | None, hata metni)

    def __init__(self, path: str, model, params: TorqueParams):
        super().__init__()
        self._path, self._model, self._params = path, model, params

    def run(self):
        try:
            s = load_csv(self._path, self._model, self._params)
        except (OSError, ValueError) as e:
            self.done.emit(None, str(e))
            return
        self.done.emit(s, "")


class RecordPage(Page):
    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        self.session: Optional[Session] = None
        self._thread: Optional[QThread] = None
        self._loader: Optional[_Loader] = None
        self._playing = False
        self._play_t0 = 0.0
        self._play_from = 0.0
        self._rate = 1.0
        self._scrub = False
        self._last_i = -1

        self.header("Kayıt", "Oturum kaydını oynat ve çözümle: hız, ivme, tork ve 3B ikizde izleme.")

        # ---- dosya seçimi
        f = Card("Kayıt dosyası")
        fl = QHBoxLayout()
        self.files = QComboBox()
        self.files.setMinimumWidth(260)
        self.b_load = QPushButton("Yükle")
        self.b_load.setObjectName("primary")
        self.b_load.setIcon(icons.icon("folder", theme.TEXT_DIM))
        self.b_load.clicked.connect(self._load_selected)
        self.b_scan = QPushButton("Yenile")
        self.b_scan.clicked.connect(self.rescan)
        self.b_browse = QPushButton("Gözat…")
        self.b_browse.clicked.connect(self._browse)
        self.b_load.setToolTip("Seçili CSV kaydını okur ve çözümler")
        self.b_scan.setIcon(icons.icon("search", theme.TEXT_DIM))
        self.b_scan.setToolTip("Kayıt klasörünü yeniden tarar")
        self.b_browse.setIcon(icons.icon("file", theme.TEXT_DIM))
        self.b_browse.setToolTip("Başka bir klasörden CSV seç")
        fl.addWidget(label("Dosya", "dim"))
        fl.addWidget(self.files, 1)
        for b in (self.b_load, self.b_scan, self.b_browse):
            fl.addWidget(b)
        f.body.addLayout(fl)
        self.info = label("Kayıt klasöründeki bir dosyayı seçip Yükle'ye basın.", "faint", wrap=True)
        f.body.addWidget(self.info)
        self.load_bar = addons.IndeterminateBar()          # okunurken akan çubuk (v1.13)
        self.load_bar.setAccessibleName("Kayıt yükleniyor")
        self.load_bar.hide()
        f.body.addWidget(self.load_bar)
        self.root.addWidget(f)

        # ---- orta: 3B ikiz + grafik
        mid = QHBoxLayout()
        mid.setSpacing(theme.SPACE_1)
        vc = Card("3B ikiz (kayıttan)")
        self.viewer = Viewer3D(ctx.ctl.model, show_buttons=True)
        self.viewer.setMinimumSize(240, 120)
        vc.body.addWidget(self.viewer, 1)
        # boş durum: kayıt yokken 3B alanında döngüyle hareket eden küçük kol ve "Kayıt aç" (v1.13)
        self.empty = motion.EmptyArm(self.viewer, "Henüz bir kayıt açılmadı. İzleme sayfasında kayıt alıp\n"
                                                  "buradan oynatabilirsiniz.", "Kayıt aç", self._open_any)
        mid.addWidget(vc, 1)

        gc = Card("Çözümleme")
        gh = QHBoxLayout()
        self.quantity = QComboBox()
        for _, t, _ in QUANTITIES:
            self.quantity.addItem(t)
        self.quantity.currentIndexChanged.connect(self._redraw_curves)
        gh.addWidget(label("Büyüklük", "dim"))
        gh.addWidget(self.quantity)
        gh.addStretch(1)
        self.peak = label("—", "faint")
        gh.addWidget(self.peak)
        gc.body.addLayout(gh)
        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget(background=theme.BG2)
        self.plot.showGrid(x=True, y=True, alpha=theme.GRID_ALPHA)
        for ax in ("left", "bottom"):
            self.plot.getAxis(ax).setTextPen(theme.TEXT)
            self.plot.getAxis(ax).setPen(theme.BORDER_STRONG)
        self.plot.setLabel("bottom", "saniye", color=theme.TEXT_DIM)
        self.plot.setMouseEnabled(False, False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        leg = self.plot.addLegend(offset=(10, 8), labelTextColor=theme.TEXT)
        leg.setBrush(pg.mkBrush(QColor(theme.CARD)))
        leg.setPen(pg.mkPen(QColor(theme.BORDER)))
        # Eğriler renk + çizgi deseniyle ayrılır (renk körlüğü).
        self.curves = [self.plot.plot(pen=pg.mkPen(col, width=2, dash=dash), name=f"{j.key} {j.name}")
                       for col, j, dash in zip(theme.SERIES, JOINTS, (None, [6, 4], [2, 4]))]
        self.cursor = pg.InfiniteLine(angle=90, pen=pg.mkPen(theme.ACCENT, width=1.5))
        self.cursor.setVisible(False)
        self.plot.addItem(self.cursor)
        gc.body.addWidget(self.plot, 1)
        mid.addWidget(gc, 1)
        self.root.addLayout(mid, 1)

        # ---- oynatma
        p = Card("Oynatma")
        pl = QGridLayout()
        self.b_play = QPushButton("Oynat")
        self.b_play.setIcon(icons.icon("play", theme.TEXT_DIM))
        self.b_play.clicked.connect(self._toggle_play)
        self.b_play.setToolTip("Kaydı seçili hızda oynatır (gerçek robota komut gönderilmez)")
        self.b_begin = QPushButton("Başa al")
        self.b_begin.setIcon(icons.icon("undo", theme.TEXT_DIM))
        self.b_begin.clicked.connect(lambda: self._seek(0.0))
        self.rate = QComboBox()
        for _, t in RATES:
            self.rate.addItem(t)
        self.rate.currentIndexChanged.connect(self._set_rate)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setAccessibleName("Kayıt konumu")
        self.slider.sliderPressed.connect(lambda: setattr(self, "_scrub", True))
        self.slider.sliderReleased.connect(self._scrub_end)
        self.slider.valueChanged.connect(self._scrub_move)
        self.slider_glow = motion.BorderGlow(self.slider, theme.ALARM, radius=theme.RADIUS_SM)
        self.pos_lbl = label("—", "readout_sm")
        self.pos_lbl.setMinimumWidth(120)
        self.pos_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.rate.setAccessibleName("Oynatma hızı")
        pl.addWidget(self.b_play, 0, 0)
        pl.addWidget(self.b_begin, 0, 1)
        pl.addWidget(label("Hız", "dim"), 0, 2)
        pl.addWidget(self.rate, 0, 3)
        pl.addWidget(self.slider, 0, 4)
        pl.addWidget(self.pos_lbl, 0, 5)
        pl.setColumnStretch(4, 1)
        p.body.addLayout(pl)
        self.state_lbl = label("Kayıt yüklenmedi.", "faint", wrap=True)
        p.body.addWidget(self.state_lbl)
        self.root.addWidget(p)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._play_tick)
        self._set_enabled(False)
        self.rescan()

    # ---- dosya ----
    def rescan(self):
        cur = self.files.currentData()
        self.files.blockSignals(True)
        self.files.clear()
        for path in list_recordings():
            size = os.path.getsize(path) / 1024.0
            self.files.addItem(f"{os.path.basename(path)}   ({size:.0f} KB)", path)
        if cur:
            i = self.files.findData(cur)
            if i >= 0:
                self.files.setCurrentIndex(i)
        self.files.blockSignals(False)
        if self.files.count() == 0:
            self.info.setText(f"Kayıt bulunamadı. İzleme sayfasından CSV kaydı başlatın "
                              f"({recordings_dir()}).")
        self.b_load.setEnabled(self.files.count() > 0)

    def _open_any(self):
        """Boş durum düğmesi: listede kayıt varsa seçiliyi yükler, yoksa dosya seçtirir."""
        if self.files.count() and self.files.currentData():
            self._load_selected()
        else:
            self._browse()

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Kayıt aç", recordings_dir(), "CSV (*.csv)")
        if path:
            self._load(path)

    def _load_selected(self):
        path = self.files.currentData()
        if path:
            self._load(path)

    def _load(self, path: str):
        if self._thread is not None:
            return
        self._stop_play()
        self.info.setText(f"Yükleniyor: {os.path.basename(path)} …")
        self.b_load.setEnabled(False)
        self.load_bar.show()
        self.load_bar.start()
        params = TorqueParams()
        self._loader = _Loader(path, self.ctx.ctl.model, params)
        self._thread = QThread(self)
        self._loader.moveToThread(self._thread)
        self._thread.started.connect(self._loader.run)
        self._loader.done.connect(self._loaded)
        self._thread.start()

    def _loaded(self, session, err: str):
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
            self._thread = None
        self._loader = None
        self.b_load.setEnabled(self.files.count() > 0)
        self.load_bar.stop()
        self.load_bar.hide()
        if session is None:
            self.session = None
            self._set_enabled(False)
            self.info.setText(f"Kayıt okunamadı: {err}")
            self.ctx.notify("error", f"Kayıt okunamadı: {err}")
            return
        self.session = session
        self._spans = session.alarm_spans()
        self.empty.hide()
        self._graph_cache = {}
        self._set_enabled(True)
        env = speed_envelope(session)
        worst = max(range(len(JOINTS)), key=lambda k: env[k][1])
        txt = (f"{session.name} · {session.n} örnek · {session.duration:.1f} sn · "
               f"{session.rate_hz:.0f} Hz" +
               (f" · {session.decimated}x seyreltildi" if session.decimated > 1 else "") +
               (f" · {session.dropped_rows} bozuk satır" if session.dropped_rows else ""))
        self.info.setText(txt)
        spans = session.alarm_spans()
        notes = [f"En zorlanan eklem {JOINTS[worst].key}: hız limitin %{env[worst][1]:.0f}'i, "
                 f"ivme %{env[worst][3]:.0f}'i."]
        if spans:
            notes.append(f"{len(spans)} alarm aralığı var (ilki {spans[0][0]:.1f}. sn).")
        notes.append("Tork, STEP analizi varsayımlarıyla tahmin; link kütleleri bilinmediği için düşük çıkar.")
        self.state_lbl.setText("  ".join(notes))
        self.ctx.notify("ok", f"Kayıt yüklendi: {session.name} ({session.duration:.0f} sn)")
        self._redraw_curves()
        self._last_i = -1
        self._seek(0.0)

    # ---- grafik ----
    def _series(self, key: str):
        s = self.session
        if s is None:
            return None
        return {"angle": s.angles, "vel": s.vel, "acc": s.acc, "torque": s.torque}.get(key)

    def _redraw_curves(self):
        s = self.session
        key, _, unit = QUANTITIES[self.quantity.currentIndex()]
        data = self._series(key)
        if s is None or data is None:
            for c in self.curves:
                c.setData([], [])
            self.peak.setText("—")
            return
        step = max(1, int(np.ceil(s.n / GRAPH_POINTS)))
        t = s.t[::step]
        for k, c in enumerate(self.curves):
            c.setData(t, data[::step, k])
        self.plot.setLabel("left", unit, color=theme.TEXT_DIM)
        self.plot.setXRange(float(s.t[0]), float(max(s.t[-1], 0.001)), padding=0.01)
        self.peak.setText("  ".join(f"{j.key} en çok {np.max(np.abs(data[:, k])):.2f}"
                                    for k, j in enumerate(JOINTS)))
        self.cursor.setVisible(True)

    # ---- oynatma ----
    def _set_enabled(self, on: bool):
        for w in (self.b_play, self.b_begin, self.slider, self.rate, self.quantity):
            w.setEnabled(on)
        if not on:
            self.pos_lbl.setText("—")
            self.cursor.setVisible(False)

    def _set_rate(self, idx: int):
        self._rate = RATES[idx][0]
        if self._playing:
            self._play_from = self._now_t()
            self._play_t0 = time.monotonic()

    def _now_t(self) -> float:
        if self.session is None:
            return 0.0
        if not self._playing:
            return self._play_from
        return self._play_from + (time.monotonic() - self._play_t0) * self._rate

    def _toggle_play(self):
        if self.session is None:
            return
        if self._playing:
            self._stop_play()
        else:
            if self._play_from >= self.session.duration - 1e-6:
                self._play_from = 0.0
            self._playing = True
            self._play_t0 = time.monotonic()
            self._timer.start()
            self.b_play.setText("Duraklat")
            self.b_play.setIcon(icons.icon("pause", theme.TEXT_DIM))

    def _stop_play(self):
        if self._playing:
            self._play_from = self._now_t()
        self._playing = False
        self._timer.stop()
        self.b_play.setText("Oynat")
        self.b_play.setIcon(icons.icon("play", theme.TEXT_DIM))

    def _seek(self, t_s: float):
        self._play_from = max(0.0, t_s)
        self._play_t0 = time.monotonic()
        self._apply_position(self._play_from)

    def _scrub_move(self, v: int):
        if self.session is None or not self._scrub:
            return
        self._apply_position(self.session.duration * v / 1000.0)

    def _scrub_end(self):
        self._scrub = False
        if self.session is not None:
            self._play_from = self.session.duration * self.slider.value() / 1000.0
            self._play_t0 = time.monotonic()

    def _play_tick(self):
        s = self.session
        if s is None:
            return
        t = self._now_t()
        if t >= s.duration:
            self._apply_position(s.duration)
            self._stop_play()
            return
        self._apply_position(t)

    def _apply_position(self, t_s: float):
        s = self.session
        if s is None:
            return
        i = s.index_at(t_s)
        if i == self._last_i and self._playing:
            return                                   # aynı örnek: etiket ve imleç değişmedi
        self._last_i = i
        self.viewer.set_angles(s.angles[i], True, bool(s.homed[i]), immediate=True)
        self.cursor.setPos(float(s.t[i]))
        if not self._scrub:
            self.slider.blockSignals(True)
            self.slider.setValue(int(1000 * t_s / max(s.duration, 1e-6)))
            self.slider.blockSignals(False)
        in_alarm = any(a <= t_s <= b for a, b in getattr(self, "_spans", ()))
        if in_alarm:
            self.slider_glow.pulse(theme.ALARM)               # alarm aralığında oynatma çubuğu kırmızı atar
        elif self.slider_glow.pulsing:
            self.slider_glow.stop()
        vals = "  ".join(f"{j.key} {s.angles[i, k]:+.1f}°" for k, j in enumerate(JOINTS))
        self.pos_lbl.setText(f"{t_s:6.2f} / {s.duration:.2f} sn   ·   {s.state_at(i)}   ·   {vals}")

    # ---- sayfa ----
    def on_shown(self, visible: bool):
        self.viewer.set_active(visible)
        if not visible:
            self._stop_play()
        else:
            self.rescan()

    def set_model(self, model):
        self.viewer.set_model(model)

    def refresh(self, s):
        """Canlı telemetri bu sayfada ikizi sürmez: gösterilen poz kayıttan gelir."""
        if self.session is None and self.ctx.ctl.recorder.active:
            self.state_lbl.setText(f"● Kayıt sürüyor: {os.path.basename(self.ctx.ctl.recorder.path)} "
                                   f"({self.ctx.ctl.recorder.rows} satır). Durdurduktan sonra Yenile → Yükle.")

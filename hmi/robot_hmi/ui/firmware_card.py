"""Ayarlar sayfasındaki "Firmware yükleme" kartı: ESP32'ye .bin yazar (esptool, ayrı süreç).

UI thread'i bloklamaz: yükleme worker thread'inde yürür, geri bildirim sinyallerle gelir.
Yükleme başlamadan önce bağlantı düzgünce kapatılır (STOP + BYE), bitince istenirse geri açılır.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QPlainTextEdit,
                               QPushButton)

from .. import flasher
from ..flasher import PROFILES, FlashJob, Image
from ..transport import SerialTransport, list_serial_ports
from . import addons, icons, motion, theme
from .widgets import WARNTEXT, Card, label

WARN = ("Yükleme sırasında ESP32 yeniden başlar: sürücüler kapanır, kol tork kaybeder ve referans silinir. "
        "Kolu destekleyin, 24 V'u kapatın.")


class FirmwareCard(Card):
    sig_line = Signal(str)
    sig_pct = Signal(int)
    sig_done = Signal(bool, str)

    def __init__(self, ctx):
        super().__init__("Firmware yükleme (ESP32)")
        self.ctx = ctx
        self._job: Optional[FlashJob] = None
        self._busy = False
        self._file: Optional[Image] = None
        self._bundled = flasher.bundled_images()
        self._reconnect = ""

        self.body.addWidget(label("ESP32'ye firmware'i buradan yükleyebilirsin; PlatformIO kurmak gerekmez. "
                                  "Önce profili seç, sonra portu. Kart BOOT düğmesi istiyorsa basılı tut.",
                                  "faint", wrap=True))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        self.cb_profile = QComboBox()
        for p in PROFILES:
            self.cb_profile.addItem(p.title, p.key)
        self.cb_profile.currentIndexChanged.connect(self._profile_changed)
        g.addWidget(label("Profil", "dim"), 0, 0)
        g.addWidget(self.cb_profile, 0, 1)
        self.cb_port = QComboBox()
        self.cb_port.setMinimumWidth(220)
        b_scan = QPushButton("Portları tara")
        b_scan.setIcon(icons.icon("search", theme.TEXT_DIM))
        b_scan.clicked.connect(self._scan)
        g.addWidget(label("Port", "dim"), 1, 0)
        g.addWidget(self.cb_port, 1, 1)
        g.addWidget(b_scan, 1, 2)
        self.body.addLayout(g)

        self.lbl_suggest = label("", WARNTEXT, wrap=True)
        self.lbl_suggest.hide()
        self.body.addWidget(self.lbl_suggest)
        self.lbl_note = label("", "faint", wrap=True)
        self.body.addWidget(self.lbl_note)
        self.lbl_img = label("", "mono", wrap=True)
        self.body.addWidget(self.lbl_img)
        row = QHBoxLayout()
        self.b_pick = QPushButton("Dosyadan .bin seç…")
        self.b_pick.setToolTip("Paketle gelmeyen bir birleşik .bin dosyası seç")
        self.b_pick.clicked.connect(self._pick)
        self.b_drop = QPushButton("Pakete dön")
        self.b_drop.setToolTip("Paketle gelen .bin dosyasına geri dön")
        self.b_drop.clicked.connect(self._drop_file)
        self.b_flash = QPushButton("Yükle")
        self.b_flash.setObjectName("primary")
        self.b_flash.setIcon(icons.icon("plug", theme.TEXT))
        self.b_flash.setToolTip("Seçili profili seçili porta yazar; ESP32 yeniden başlar ve kol tork kaybeder")
        self.b_flash.clicked.connect(self._start)
        self.b_cancel = QPushButton("İptal")
        self.b_cancel.setObjectName("danger")
        self.b_cancel.setToolTip("Yüklemeyi durdurur (esptool süreci öldürülür)")
        self.b_cancel.clicked.connect(self._cancel)
        row.addWidget(self.b_pick)
        row.addWidget(self.b_drop)
        row.addStretch(1)
        row.addWidget(self.b_cancel)
        row.addWidget(self.b_flash)
        self.body.addLayout(row)

        # İlerleme (v1.12): çipe bağlanırken akan bekleme çubuğu, yazarken yüzdeye akarak dolan çubuk;
        # hata olursa kırmızı kalır. Yüzde sağda sayı olarak da yazar.
        self.bar = addons.ProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setAccessibleName("Yükleme ilerlemesi")
        self.bar_wait = addons.IndeterminateBar()
        self.bar_wait.setAccessibleName("Çipe bağlanılıyor")
        self.bar_wait.hide()
        self.lbl_pct = label("%0", "mono")
        self.lbl_pct.setMinimumWidth(44)
        self.lbl_pct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        brow = QHBoxLayout()
        brow.setSpacing(theme.SPACE_3)
        brow.addWidget(self.bar, 1)
        brow.addWidget(self.bar_wait, 1)
        brow.addWidget(self.lbl_pct)
        self.body.addLayout(brow)
        self.done_glow = motion.BorderGlow(self, theme.OK_LED, inset=theme.SHADOW)   # bitince bir kez yeşil
        self.lbl_state = label("Hazır.", "dim", wrap=True)
        self.body.addWidget(self.lbl_state)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumBlockCount(400)
        self.out.setFixedHeight(96)
        self.body.addWidget(self.out)

        self.sig_line.connect(self._on_line)
        self.sig_pct.connect(self._on_pct)
        self.sig_done.connect(self._on_done)
        self._scan()
        prefs = getattr(ctx.window, "prefs", None)
        last = str(prefs.value("firmware/profile", "") or "") if prefs is not None else ""
        idx = self.cb_profile.findData(last)
        if idx >= 0:
            self.cb_profile.setCurrentIndex(idx)
        self._profile_changed()

    # ------------------------------------------------------------- öneri
    def suggest(self, port: str, board_fw: str, new_fw: str):
        """Karttaki firmware paketle gelenden eskiyse: kartı işaretle, portu seç. Yükleme yine onayla."""
        self._file = None
        self._scan()
        idx = self.cb_port.findData(port)
        if idx >= 0:
            self.cb_port.setCurrentIndex(idx)
        self.lbl_suggest.setText(f"Kartta {board_fw}, bu sürümle {new_fw} geliyor. Motorları kapatıp profili "
                                 f"kontrol edin ve Yükle'ye basın.")
        self.lbl_suggest.show()
        self._profile_changed()

    def clear_suggestion(self):
        self.lbl_suggest.hide()

    # ------------------------------------------------------------------ durum
    @property
    def busy(self) -> bool:
        return self._busy

    def shutdown(self):
        """Pencere kapanırken: süreci öldür, sinyal beklemeyi bırak."""
        if self._job:
            self._job.cancel()
        self._busy = False

    def _emit(self, sig, *args):
        """Worker thread'den sinyal: kart kapanmışsa sessizce düş."""
        try:
            sig.emit(*args)
        except RuntimeError:
            pass

    def image(self) -> Optional[Image]:
        if self._file is not None:
            return self._file
        return self._bundled.get(self.cb_profile.currentData())

    def _profile_changed(self, *_):
        key = self.cb_profile.currentData()
        note = next((p.note for p in PROFILES if p.key == key), "")
        self.lbl_note.setText(note)
        img = self.image()
        if img is None:
            self.lbl_img.setText(f"{key}.bin pakette yok — .bin dosyasını kendin seç "
                                 f"(GitHub Actions 'Firmware .bin' artifact'i ya da sürüm notları).")
        else:
            self.lbl_img.setText(f"Yüklenecek: {img.describe()}")
        self.b_drop.setVisible(self._file is not None)
        self._update_buttons()

    def _scan(self):
        cur = self.cb_port.currentData()
        ports = list_serial_ports()
        self.cb_port.blockSignals(True)
        self.cb_port.clear()
        for dev, desc in ports:
            self.cb_port.addItem(f"{dev} — {desc}", dev)
        if not ports:
            self.cb_port.addItem("Seri port bulunamadı", "")
        idx = self.cb_port.findData(cur)
        if idx >= 0:
            self.cb_port.setCurrentIndex(idx)
        self.cb_port.blockSignals(False)
        self._update_buttons()

    def _pick(self):
        start = flasher.bundled_dir() if os.path.isdir(flasher.bundled_dir()) else ""
        path, _ = QFileDialog.getOpenFileName(self, "Firmware .bin seç", start, "Firmware (*.bin)")
        if not path:
            return
        try:
            self._file = flasher.image_from_file(path)
        except OSError as e:
            self.ctx.notify("error", f"Dosya okunamadı: {e}")
            return
        self._profile_changed()

    def _drop_file(self):
        self._file = None
        self._profile_changed()

    def _update_buttons(self):
        busy = self.busy
        ok = bool(self.cb_port.currentData()) and self.image() is not None
        self.b_flash.setEnabled(ok and not busy)
        self.b_cancel.setEnabled(busy)
        for w in (self.cb_profile, self.cb_port, self.b_pick, self.b_drop):
            w.setEnabled(not busy)
        if not ok and not busy:
            self.b_flash.setToolTip("Port ve .bin gerekli" if self.image() is None else "Seri port seç")
        else:
            self.b_flash.setToolTip(WARN)

    def refresh(self, s=None):
        self._update_buttons()

    # ------------------------------------------------------------------ yükleme
    def _start(self):
        if self.busy:
            return
        if not self.ctx.require_engineer("firmware yükleme"):
            return
        ctl = self.ctx.ctl
        s = self.ctx.store.snapshot()
        if ctl.runner.active:
            self.ctx.notify("warn", "Program çalışıyor: önce durdurun.")
            return
        if s.moving:
            self.ctx.notify("warn", "Kol hareket ediyor: önce durmasını bekleyin.")
            return
        if s.connected and s.enabled:
            self.ctx.notify("warn", "Motorlar açık: önce Motorları kapat'a basın, kolu destekleyin.")
            return
        port = self.cb_port.currentData()
        img = self.image()
        if not port or img is None:
            return
        why = flasher.verify(img)
        if why:
            self.ctx.notify("error", why)
            return
        prof = next((p for p in PROFILES if p.key == self.cb_profile.currentData()), None)
        note = prof.note if (prof and self._file is None) else ""
        if not self.ctx.confirm("Firmware yükle",
                                f"{port} portuna {img.name} yüklenecek.\n\n{WARN}" + (f"\n\n{note}" if note else ""),
                                "Yükle", danger=True):
            return
        self._reconnect = s.port if (s.connected and s.port == port) else ""
        self.out.clear()
        self._bar_reset(waiting=True)
        self.lbl_state.setText("Yükleniyor…")
        window = self.ctx.window
        if hasattr(window, "_busy_link"):
            window._busy_link = True
        self._busy = True
        self._job = FlashJob(flasher.write_argv(port, img),
                             on_line=lambda line: self._emit(self.sig_line, line),
                             on_progress=lambda pct: self._emit(self.sig_pct, pct),
                             on_done=lambda ok, why: self._emit(self.sig_done, ok, why))
        self._update_buttons()
        threading.Thread(target=self._run, args=(port, self._job), name="flash-ui", daemon=True).start()

    def _run(self, port: str, job: FlashJob):
        if self._reconnect:
            self.ctx.ctl.disconnect()                    # STOP + BYE, port serbest kalsın
        job.run()

    def _cancel(self):
        if self._job:
            self.lbl_state.setText("İptal ediliyor…")
            self._job.cancel()

    def _on_line(self, line: str):
        self.out.appendPlainText(line)

    def _bar_reset(self, waiting: bool):
        self.bar.resume()                                # önceki hatanın kırmızısı kalkar
        self.bar.setValue(0)
        self.lbl_pct.setText("%0")
        self.bar.setVisible(not waiting)
        self.bar_wait.setVisible(waiting)
        if waiting:
            self.bar_wait.start()
        else:
            self.bar_wait.stop()
        self.b_flash.setIcon(icons.spin_icon(self.b_flash) if waiting else icons.icon("plug", theme.TEXT))

    def _bar_show(self, pct: int):
        if not self.bar_wait.isHidden():
            self.bar_wait.stop()
            self.bar_wait.hide()
            self.bar.show()
        self.bar.setValue(pct)
        self.lbl_pct.setText(f"%{pct}")

    def _on_pct(self, pct: int):
        self._bar_show(pct)
        self.lbl_state.setText(f"Yazılıyor… %{pct}")

    def _on_done(self, ok: bool, why: str):
        job, self._job = self._job, None
        self._busy = False
        window = self.ctx.window
        if hasattr(window, "_busy_link"):
            window._busy_link = False
        chip = f" ({job.chip})" if job and job.chip else ""
        if ok:
            self.lbl_suggest.hide()
            prefs = getattr(self.ctx.window, "prefs", None)
            if prefs is not None and self._file is None:
                prefs.setValue("firmware/profile", self.cb_profile.currentData())
            self._bar_show(100)
            self.done_glow.flash(theme.OK_LED)
            self.lbl_state.setText(f"Yükleme tamam{chip}. Bağlanıp seri konsolda BOOT satırını doğrulayın.")
            self.ctx.notify("ok", f"Firmware yüklendi{chip}.")
            if self._reconnect:
                threading.Thread(target=self._relink, args=(self._reconnect,), name="flash-relink",
                                 daemon=True).start()
        else:
            self._bar_show(self.bar.value())
            self.bar.error()
            self.lbl_state.setText(why)
            self.ctx.notify("error", f"Firmware yüklenemedi: {why}")
        self.b_flash.setIcon(icons.icon("plug", theme.TEXT))
        self._reconnect = ""
        self._update_buttons()

    def _relink(self, port: str):
        time.sleep(1.5)                                  # hard_reset sonrası port yeniden belirsin
        self.ctx.ctl.connect(SerialTransport(port))

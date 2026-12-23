"""Program sayfası: Teach & Playback (nokta kaydet, düzenle, kaydet/yükle, çalıştır)."""
from __future__ import annotations

import copy
import os
import time
from typing import Optional

import numpy as np
from PySide6.QtCore import QEasingCurve, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QValidator
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QHeaderView, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QSplitter,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...config import BLEND_MAX_FRAC, J4_MAX_DEG, J4_MIN_DEG, JOINTS, data_dir
from ...program import MOVE_TYPES, BLEND_MAX, EditHistory, Program, Step
from ...collision import program_preview
from ...workspace import check_program, program_duration
from .. import addons, icons, motion, theme
from ..fit import ColumnFit
from ..viewer3d import Viewer3D
from ..widgets import Card, empty_state, label, set_role
from .base import Ctx, Page

MODES = (("once", "Bir kez"), ("loop", "Döngü"), ("step", "Adım adım"))
TYPE_TEXT = {"MOVE_J": "MoveJ", "MOVE_L": "MoveL", "WAIT": "Bekle", "GRIPPER": "Gripper", "J4": "Bilek J4"}
LIVE_PREVIEW_MS = 30      # Seçili adım düzenlenirken 3B önizleme en sık ~33 Hz tazelenir


def _btn(text, icon=None, obj="", tip=""):
    b = QPushButton(text)
    if icon:
        b.setIcon(icons.icon(icon, theme.TEXT_DIM))
    if obj:
        b.setObjectName(obj)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip if not text else f"{text}: {tip}")
    elif not text:
        b.setAccessibleName(icon or "")
    return b


class ProgramPage(Page):
    preview_requested = Signal(bool)          # kuru koşu önizlemesi başladı / durdu

    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        self.program = Program()
        self.path: Optional[str] = None
        self.history = EditHistory()
        self._last_run_key = None
        self._last_hist_key = None
        self._loading = False          # _on_select alanları doldururken kirli işareti çıkmasın
        self._ed_dirty = False

        h = self.header("Program", "Noktaları öğretin, sıralayın, kaydedin ve çalıştırın (MOVE_J / MOVE_L / WAIT / GRIPPER / J4).")
        self.b_undo = _btn("", "undo", tip="Geri al  (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = _btn("", "redo", tip="Yinele  (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        for b in (self.b_undo, self.b_redo):
            h.addWidget(b)
        for text, ic, fn, sc in (("Yeni", "file", self.new, "Ctrl+N"), ("Aç…", "folder", self.open, "Ctrl+O"),
                                 ("Kaydet", "save", self.save, "Ctrl+S"),
                                 ("Farklı kaydet…", "copy", self.save_as, "Ctrl+Shift+S")):
            b = _btn(text, ic, tip=f"{text}  ({sc})")
            b.clicked.connect(fn)
            if ic == "save":
                self.b_save = b
            h.addWidget(b)
            QShortcut(QKeySequence(sc), self, activated=fn)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(4)
        split.setChildrenCollapsible(False)
        self.root.addWidget(split, 1)

        # ---- sağ orta: adım listesi
        left = Card("Adımlar")
        self.name_edit = QLineEdit(self.program.name)
        self.name_edit.setPlaceholderText("Program adı")
        self.name_edit.textEdited.connect(self._rename)
        left.add_header_widget(self.name_edit)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["#", "TİP", "AD", "DETAY"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(2, 130)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.itemSelectionChanged.connect(self._on_select)
        self.empty = empty_state("Program boş.\nKolu istediğiniz poza getirip \"Mevcut pozu ekle\" ile "
                                 "ilk noktayı öğretin.")
        left.body.addWidget(self.empty)
        left.body.addWidget(self.table, 1)
        tb = QHBoxLayout()
        self.b_teach = _btn("Pozu ekle", "teach", "primary", "Kolun şu anki eklem açılarını MOVE_J olarak ekler")
        self.b_teach.clicked.connect(self.add_current_pose)
        self.b_wait = _btn("Bekleme", "plus")
        self.b_wait.clicked.connect(lambda: self._insert(Step("WAIT", "Bekle", seconds=1.0)))
        self.b_grip = _btn("Gripper", "plus", tip="Gripper adımı ekler: gripper'ın şu anki açıklığını kaydeder "
                                                  "(Kontrol > Gripper > Tut ile nesneyi kavratıp ekleyin)")
        self.b_grip.clicked.connect(self._add_gripper_step)
        self.b_j4 = _btn("J4", "plus", tip="J4 adımı ekler: bileğin şu anki açısını kaydeder "
                                                 "(Kontrol > J4 · Bilek ile döndürüp ekleyin)")
        self.b_j4.clicked.connect(self._add_j4_step)
        self.b_up = _btn("", "up", tip="Yukarı taşı")
        self.b_up.clicked.connect(lambda: self._move_sel(-1))
        self.b_down = _btn("", "down", tip="Aşağı taşı")
        self.b_down.clicked.connect(lambda: self._move_sel(+1))
        self.b_del = _btn("", "trash", tip="Sil")
        self.b_del.clicked.connect(self._delete_sel)
        tb.setSpacing(theme.SPACE_2)
        for b in (self.b_teach, self.b_wait, self.b_grip, self.b_j4):
            tb.addWidget(b)
        tb.addStretch(1)
        for b in (self.b_up, self.b_down, self.b_del):     # sırala/sil: başlık satırında, ad kutusunun yanında
            left.add_header_widget(b)
        left.body.addLayout(tb)
        self.table.setMinimumHeight(64)
        # Boyu kartın kalan yerinden gelir: tablonun önerdiği boy sütunu kaydırma çubuğuna itmesin.
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)

        # ---- sağ sütun: çalıştırma, adımlar, seçili adım (altta). Sol: büyük önizleme.
        right = QWidget()
        right.setObjectName("page")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)                 # kartların gölge payı aralığı zaten veriyor

        run = Card("Çalıştır")
        r1 = QHBoxLayout()
        self.mode = QComboBox()
        for _, t in MODES:
            self.mode.addItem(t)
        r1.setSpacing(theme.SPACE_2)
        self.b_run = _btn("Başlat", "play", "primary")
        self.b_run.clicked.connect(self._run)
        self.b_pause = _btn("Duraklat", "pause")
        self.b_pause.clicked.connect(self._pause_resume)
        self.b_abort = _btn("Programı durdur", "stop", tip="Programı durdurur ve kolu kontrollü durdurur")
        self.b_abort.clicked.connect(lambda: self.ctx.ctl.stop())
        self.b_check = _btn("Denetle", "target", tip="Programı kuru kuruya planla: erişim, limit, "
                                                     "tekillik, zemin ve köşe geçişleri")
        self.b_check.clicked.connect(self._check)
        self.b_preview = _btn("Önizle", "preview", tip="Kuru koşu: planlanan yolu 3B ikizde oynat, "
                                                   "çarpışmaları işaretle. Hiçbir komut gönderilmez.")
        self.b_preview.clicked.connect(self._preview)
        for b in (self.b_run, self.b_pause, self.b_abort):
            r1.addWidget(b, 1)
        run.body.addLayout(r1)
        # İkinci satır: çalıştırma modu solda, kuru koşu (komut göndermeyen denetim) sağda.
        r2 = QHBoxLayout()
        r2.setSpacing(theme.SPACE_2)
        r2.addWidget(label("Mod", "dim"))
        r2.addWidget(self.mode)
        r2.addStretch(1)
        r2.addWidget(label("Kuru koşu", "faint"))
        for b in (self.b_check, self.b_preview):
            r2.addWidget(b)
        run.body.addLayout(r2)
        # Kaldığı yerden devam (fark analizi #12): alarm / STOP / kopma sonrası yarıda kalan adımdan
        self.resume_row = QWidget()
        r3 = QHBoxLayout(self.resume_row)
        r3.setContentsMargins(0, 0, 0, 0)
        r3.setSpacing(theme.SPACE_2)
        self.lbl_resume = label("", "faint", wrap=True)
        self.b_resume = _btn("Kaldığı yerden devam", "play",
                             tip="Yarıda kalan adımı baştan çalıştırır: kol bulunduğu yerden o adımın hedefine gider")
        self.b_resume.clicked.connect(self._resume)
        r3.addWidget(self.lbl_resume, 1)
        r3.addWidget(self.b_resume)
        self.resume_row.hide()
        run.body.addWidget(self.resume_row)
        self.run_status = label("Hazır değil", "dim", wrap=True)
        run.add_header_widget(self.run_status)      # durum başlık satırında: kart bir satır kısalır
        # toplam ilerleme halkası (yalnız program çalışırken)
        self.run_ring = addons.ProgressRing(size=20, stroke=3)
        self.run_ring.setRange(0, 100)
        self.run_ring.setToolTip("Programın tamamlanan kısmı")
        self.run_ring.setAccessibleName("Program ilerlemesi")
        self.run_ring.hide()
        run.add_header_widget(self.run_ring)
        rl.addWidget(run)
        rl.addWidget(left, 1)

        ed = Card("Seçili adım")
        self.editor = QStackedWidget()
        self.editor.addWidget(label("Düzenlemek için listeden bir adım seçin.", "faint"))
        # MOVE_J düzenleyici
        mj = QWidget()
        g = QGridLayout(mj)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(theme.SPACE_2)
        g.setVerticalSpacing(theme.SPACE_1)
        # Sıkı ızgara: eklemler yan yana (etiket üstte), hareket tipi ve blend tek satırda.
        self.e_name = QLineEdit()
        self.e_name.setPlaceholderText("Adım adı")
        self.e_name.setAccessibleName("Adım adı")
        g.addWidget(label("Ad", "dim"), 0, 0)
        g.addWidget(self.e_name, 1, 0)
        self.e_ang = []
        for i, j in enumerate(JOINTS):
            sp = QDoubleSpinBox()
            sp.setRange(j.min_deg, j.max_deg)
            sp.setDecimals(2)
            sp.setSuffix(" °")
            sp.setKeyboardTracking(False)
            sp.setAccessibleName(f"{j.key} {j.name}")
            g.addWidget(label(f"{j.key} {j.name}", "dim"), 2, i)
            g.addWidget(sp, 3, i)
            self.e_ang.append(sp)
        self.b_apply = _btn("Uygula", "check", tip="Alanlardaki değerleri seçili adıma yazar")
        self.b_apply.clicked.connect(self._apply_edit)
        self.b_retouch = _btn("Pozla güncelle", "teach", tip="Seçili adımı kolun şu anki pozuyla günceller")
        self.b_retouch.clicked.connect(self._retouch)
        self.b_goto = _btn("Bu noktaya git", "target", "primary",
                           tip="Kolu gerçekten bu noktaya götürür (MoveJ)")
        self.b_goto.clicked.connect(self._goto_sel)
        self.e_type = QComboBox()
        self.e_type.addItems(["MoveJ · hızlı, yay çizer", "MoveL · uç düz çizgide"])
        g.addWidget(label("Hareket", "dim"), 0, 1)
        g.addWidget(self.e_type, 1, 1)
        self.e_blend = QDoubleSpinBox()
        self.e_blend.setRange(0, BLEND_MAX)
        self.e_blend.setDecimals(1)
        self.e_blend.setToolTip("0: bu noktada tam dur. Büyükse köşe yuvarlatılır ve sonraki aynı tipteki "
                                f"adıma durmadan geçilir (en çok komşu parçanın %{BLEND_MAX_FRAC * 100:.0f}'i).")
        self.e_type.currentIndexChanged.connect(self._type_changed)
        g.addWidget(label("Köşe geçişi", "dim"), 0, 2)
        g.addWidget(self.e_blend, 1, 2)
        bt = QHBoxLayout()
        bt.setSpacing(theme.SPACE_2)
        bt.setContentsMargins(0, 0, 0, 0)
        bt.addWidget(self.b_retouch)
        bt.addWidget(self.b_apply)
        bt.addStretch(1)
        bt.addWidget(self.b_goto)
        g.addLayout(bt, 4, 0, 1, 3)
        for col in range(3):
            g.setColumnStretch(col, 1)
        self.editor.addWidget(mj)
        # WAIT düzenleyici
        wt = QWidget()
        g2 = QGridLayout(wt)
        g2.setContentsMargins(0, 0, 0, 0)
        self.w_name = QLineEdit()
        self.w_sec = QDoubleSpinBox()
        self.w_sec.setRange(0, 3600)
        self.w_sec.setDecimals(1)
        self.w_sec.setSuffix(" sn")
        b_apply2 = _btn("Uygula", "check")
        b_apply2.clicked.connect(self._apply_edit)
        g2.addWidget(label("Ad", "dim"), 0, 0)
        g2.addWidget(self.w_name, 0, 1)
        g2.addWidget(label("Süre", "dim"), 1, 0)
        g2.addWidget(self.w_sec, 1, 1)
        g2.addWidget(b_apply2, 2, 1)
        self.editor.addWidget(wt)
        # GRIPPER düzenleyici (açıklık %: 0 kapalı, 100 açık)
        gt = QWidget()
        g3 = QGridLayout(gt)
        g3.setContentsMargins(0, 0, 0, 0)
        self.g_name = QLineEdit()
        self.g_pct = QDoubleSpinBox()
        self.g_pct.setRange(0, 100)
        self.g_pct.setDecimals(0)
        self.g_pct.setSuffix(" % açık")
        self.g_pct.setSingleStep(10)
        b_gclose = _btn("Kapalı")
        b_gclose.clicked.connect(lambda: self.g_pct.setValue(0))
        b_gopen = _btn("Açık")
        b_gopen.clicked.connect(lambda: self.g_pct.setValue(100))
        b_gnow = _btn("Şu anki")
        b_gnow.setToolTip("Gripper'ın şu anki açıklığını al (nesneyi Tut ile kavratıp öğretin: tam kapanmaz, ezmez)")
        b_gnow.clicked.connect(self._grip_from_device)
        b_apply3 = _btn("Uygula", "check")
        b_apply3.clicked.connect(self._apply_edit)
        quick = QHBoxLayout()
        quick.setSpacing(theme.SPACE_2)
        quick.addWidget(b_gclose)
        quick.addWidget(b_gopen)
        quick.addWidget(b_gnow)
        quick.addStretch(1)
        g3.addWidget(label("Ad", "dim"), 0, 0)
        g3.addWidget(self.g_name, 0, 1)
        g3.addWidget(label("Açıklık", "dim"), 1, 0)
        g3.addWidget(self.g_pct, 1, 1)
        g3.addLayout(quick, 2, 1)
        g3.addWidget(b_apply3, 3, 1)
        self.editor.addWidget(gt)
        # J4 düzenleyici (bilek açısı, °)
        jt = QWidget()
        g4 = QGridLayout(jt)
        g4.setContentsMargins(0, 0, 0, 0)
        self.j_name = QLineEdit()
        self.j_deg = QDoubleSpinBox()
        self.j_deg.setRange(J4_MIN_DEG, J4_MAX_DEG)
        self.j_deg.setDecimals(1)
        self.j_deg.setSuffix(" °")
        self.j_deg.setSingleStep(5)
        b_j0 = _btn("0°")
        b_j0.clicked.connect(lambda: self.j_deg.setValue(0))
        b_jnow = _btn("Şu anki")
        b_jnow.setToolTip("Bileğin şu anki açısını al")
        b_jnow.clicked.connect(self._j4_from_device)
        b_apply4 = _btn("Uygula", "check")
        b_apply4.clicked.connect(self._apply_edit)
        quick4 = QHBoxLayout()
        quick4.setSpacing(theme.SPACE_2)
        quick4.addWidget(b_j0)
        quick4.addWidget(b_jnow)
        quick4.addStretch(1)
        g4.addWidget(label("Ad", "dim"), 0, 0)
        g4.addWidget(self.j_name, 0, 1)
        g4.addWidget(label("Açı", "dim"), 1, 0)
        g4.addWidget(self.j_deg, 1, 1)
        g4.addLayout(quick4, 2, 1)
        g4.addWidget(b_apply4, 3, 1)
        self.editor.addWidget(jt)
        ed.body.addWidget(self.editor)
        self.ed_card = ed
        for wdg in [self.e_name, self.e_blend, self.w_name, self.w_sec, self.g_name, self.g_pct,
                    self.j_name, self.j_deg] + self.e_ang:
            sig = getattr(wdg, "textEdited", None) or wdg.valueChanged
            sig.connect(self._mark_editor_dirty)
        # Canlı önizleme (v1.16.0): açı ve hareket tipi değiştikçe soldaki ikizde hayalet kol ve yol anlık
        # güncellenir. Yalnız görüntü: program, tablo ve robot "Uygula"ya kadar değişmez.
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(LIVE_PREVIEW_MS)
        self._live_timer.timeout.connect(self._live_preview)
        for sp in self.e_ang:
            sp.valueChanged.connect(self._schedule_live)
            sp.lineEdit().textEdited.connect(self._schedule_live)     # yazarken de (Enter beklemeden)
        self.e_type.currentIndexChanged.connect(self._schedule_live)
        rl.addWidget(ed)

        pv = Card("Önizleme")
        self.viewer = Viewer3D(ctx.ctl.model, show_buttons=False)
        self.viewer.setMinimumHeight(130)
        pv.body.addWidget(self.viewer, 1)
        # çalışırken adım şeridi: biten adımlar dolu, çalışan adım dolarak ilerler (v1.13)
        self.strip = motion.StepStrip()
        self.strip.hide()
        pv.body.addWidget(self.strip)
        self._step_mark = None              # (adım indeksi, başlangıç zamanı, başlangıç açıları, gripper, j4)
        self.check_marks = {}
        # çalışan satırın zemini nabız gibi atar
        self._row_k = 0.0
        self._row_pulse = motion.anim(self, 1200, self._row_step, ease=QEasingCurve.InOutSine, loops=-1)
        self._row_pulse.setKeyValueAt(0.5, 1.0)
        self._row_pulse.setEndValue(0.0)
        self._row_idx = -1
        lw = QWidget()
        lw.setObjectName("page")
        self.left_col = QVBoxLayout(lw)
        self.left_col.setContentsMargins(0, 0, 0, 0)
        self.left_col.setSpacing(0)
        self.left_col.addWidget(pv, 1)
        split.addWidget(lw)
        # Kısa pencerede sağ sütun kaydırılır; uzun pencerede adım listesi boşluğu doldurur.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(right)
        scroll.setMinimumWidth(500)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([820, 540])
        # Kısa ekranda sağ sütun taşarsa Seçili adım kartı önizlemenin altına geçer: kaydırma gerekmez.
        self.ed_fit = ColumnFit(scroll, self.ed_card, rl, lambda: rl.count(), self.left_col)
        self._refresh_table()

    # ------------------------------------------------------------ geri al / yinele
    @property
    def dirty(self) -> bool:
        """Kaydedilmiş duruma göre değişiklik var mı (geri alma da bu işareti geri alır)."""
        return not self.history.clean

    @dirty.setter
    def dirty(self, value: bool):
        if not value:
            self.history.mark_clean()

    def _edit(self, label: str, fn, coalesce_key: Optional[str] = None, select: int = -1) -> bool:
        """Bir düzenlemeyi yığına kaydederek uygular. fn() False dönerse hiçbir şey kaydedilmez."""
        if self.ctx.ctl.runner.active:
            return False
        if self.ctx.ctl.auto:
            self.ctx.notify("warn", "Otomatik modda program düzenlenmez (üst bardan Manuel'e geçin)")
            return False
        self.history.begin(self.program)
        try:
            r = fn()
        except Exception:
            self.history.abort()
            raise
        if r is False:
            self.history.abort()
            return False
        self.history.commit(self.program, label, coalesce_key)
        self._refresh_table(select=r if isinstance(r, int) and not isinstance(r, bool) else select)
        return True

    def _restore(self, program: Optional[Program], what: str):
        if program is None:
            return
        self.program = program
        self.name_edit.setText(self.program.name)
        self._refresh_table(select=min(self._sel(), len(self.program.steps) - 1))
        self.ctx.notify("info", what)

    def undo(self):
        if self.ctx.ctl.runner.active or self.ctx.ctl.auto or not self.history.can_undo:
            return
        label = self.history.undo_label
        self._restore(self.history.undo(), f"Geri alındı: {label}")

    def redo(self):
        if self.ctx.ctl.runner.active or self.ctx.ctl.auto or not self.history.can_redo:
            return
        label = self.history.redo_label
        self._restore(self.history.redo(), f"Yinelendi: {label}")

    # ------------------------------------------------------------ dosya
    def _title(self) -> str:
        return os.path.basename(self.path) if self.path else "kaydedilmedi"

    def _confirm_discard(self) -> bool:
        return not self.dirty or self.ctx.confirm("Kaydedilmemiş değişiklik",
                                                  "Programdaki değişiklikler kaydedilmedi. Yine de devam edilsin mi?",
                                                  "Değişiklikleri at", danger=True)

    def new(self):
        if self.ctx.ctl.runner.active or not self._confirm_discard():
            return
        self.program, self.path = Program(), None
        self.history.reset()
        self.name_edit.setText(self.program.name)
        self._refresh_table()

    def _dir(self):
        d = os.path.join(data_dir(), "programs")
        os.makedirs(d, exist_ok=True)
        return d

    def open(self):
        if self.ctx.ctl.runner.active or not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Program aç", self._dir(), "Robot programı (*.json)")
        if not path:
            return
        try:
            self.program = Program.load(path)
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.ctx.notify("error", f"Program açılamadı: {e}")
            return
        self.path = path
        self.history.reset()
        self.name_edit.setText(self.program.name)
        self._refresh_table()
        self.ctx.notify("ok", f"Program açıldı: {os.path.basename(path)} ({len(self.program.steps)} adım)")

    def save(self) -> bool:
        if not self.path:
            return self.save_as()
        try:
            self.program.save(self.path)
        except (OSError, ValueError) as e:
            self.ctx.notify("error", f"Kaydedilemedi: {e}")
            return False
        self.history.mark_clean()
        self.ctx.notify("ok", f"Kaydedildi: {os.path.basename(self.path)}")
        if hasattr(self, "b_save"):                               # Kaydet ikonunda tik çizilir (v1.13)
            motion.play_tick_icon(self.b_save, theme.OK_LED, restore=icons.icon("save", theme.TEXT_DIM))
        return True

    def save_as(self) -> bool:
        name = "".join(c for c in self.program.name if c.isalnum() or c in " -_").strip() or "program"
        path, _ = QFileDialog.getSaveFileName(self, "Programı kaydet", os.path.join(self._dir(), name + ".json"),
                                              "Robot programı (*.json)")
        if not path:
            return False
        self.path = path if path.lower().endswith(".json") else path + ".json"
        return self.save()

    # ------------------------------------------------------------ düzenleme
    def _rename(self, text):
        self.history.begin(self.program)
        self.program.name = text.strip() or "Program"
        self.history.commit(self.program, "program adı", coalesce_key="name")   # yazarken tek adım

    def _sel(self) -> int:
        rows = self.table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _insert(self, step: Step):
        def do():
            i = self._sel()
            i = len(self.program.steps) if i < 0 else i + 1
            self.program.steps.insert(i, step)
            return i
        return self._edit(f"{step.name or step.type} eklendi", do)

    def _current_grip(self):
        s = self.ctx.store.snapshot()
        return round(s.gripper) if (s.connected and s.has_gripper and s.gripper is not None) else None

    def _add_gripper_step(self):
        pos = self._current_grip()
        if pos is None:
            self._insert(Step("GRIPPER", "Kapat", grip=0.0))
        else:
            self._insert(Step("GRIPPER", "Aç" if pos >= 100 else "Kapat" if pos <= 0 else "Tut", grip=float(pos)))

    def _current_j4(self):
        s = self.ctx.store.snapshot()
        return round(s.j4, 1) if (s.connected and s.has_j4 and s.j4 is not None) else None

    def _add_j4_step(self):
        deg = self._current_j4()
        self._insert(Step("J4", "Bilek", j4=0.0 if deg is None else float(deg)))

    def _j4_from_device(self):
        deg = self._current_j4()
        if deg is None:
            self.ctx.notify("warn", "J4 açısı bilinmiyor: bağlanın ve J4'ü bir açıya gönderin")
            return
        self.j_deg.setValue(deg)

    def _grip_from_device(self):
        pos = self._current_grip()
        if pos is None:
            self.ctx.notify("warn", "Gripper açıklığı bilinmiyor: bağlanın ve gripper'ı konumlandırın")
            return
        self.g_pct.setValue(pos)

    def add_current_pose(self):
        s = self.ctx.store.snapshot()
        if not (s.connected and s.homed and not s.tlm_stale):
            self.ctx.notify("warn", "Nokta kaydı için bağlı ve referanslı (ZERO) olmalı")
            return
        n = sum(1 for st in self.program.steps if st.type in MOVE_TYPES) + 1
        if not self._insert(Step("MOVE_J", f"P{n}", angles=[round(a, 2) for a in s.angles])):
            self.ctx.notify("warn", "Program çalışıyor: nokta eklenmedi")
            return
        self.ctx.notify("ok", f"P{n} eklendi")

    def _move_sel(self, d: int):
        def do():
            i = self._sel()
            j = i + d
            if i < 0 or not 0 <= j < len(self.program.steps):
                return False
            st = self.program.steps
            st[i], st[j] = st[j], st[i]
            return j
        self._edit("adım taşındı", do)

    def _delete_sel(self):
        i = self._sel()
        if i < 0:
            return

        def do():
            del self.program.steps[i]
            return min(i, len(self.program.steps) - 1)
        name = self.program.steps[i].name or self.program.steps[i].type
        self._edit(f"{name} silindi", do)

    def _apply_edit(self):
        self._clear_editor_dirty()

        def do():
            i = self._sel()
            if i < 0:
                return False
            st = copy.deepcopy(self.program.steps[i])
            if st.type in MOVE_TYPES:
                st.type = MOVE_TYPES[self.e_type.currentIndex()]
                st.name = self.e_name.text().strip() or st.name
                st.angles = [round(sp.value(), 3) for sp in self.e_ang]
                st.blend = round(self.e_blend.value(), 2)
            elif st.type == "GRIPPER":
                st.name = self.g_name.text().strip() or st.name
                st.grip = float(self.g_pct.value())
            elif st.type == "J4":
                st.name = self.j_name.text().strip() or st.name
                st.j4 = round(float(self.j_deg.value()), 1)
            else:
                st.name = self.w_name.text().strip() or st.name
                st.seconds = self.w_sec.value()
            try:
                st.validate()
            except ValueError as e:
                self.ctx.notify("warn", str(e))
                return False
            self.program.steps[i] = st
            return i
        self._edit("adım düzenlendi", do)

    def _retouch(self):
        s = self.ctx.store.snapshot()
        if not (s.connected and s.homed):
            self.ctx.notify("warn", "Bağlı ve referanslı olmalı")
            return
        self._loading = True
        try:
            for sp, a in zip(self.e_ang, s.angles):
                sp.setValue(a)
        finally:
            self._loading = False
        self._apply_edit()

    def _goto_sel(self):
        i = self._sel()
        if i >= 0 and self.program.steps[i].type in MOVE_TYPES:
            self.ctx.report(self.ctx.ctl.move_j(self.program.steps[i].angles), "Noktaya gidiliyor")

    def _refresh_table(self, select: int = -1):
        st = self.program.steps
        self.check_marks = {}                  # program değişti: eski denetim işaretleri geçersiz
        self.table.blockSignals(True)
        self.table.setRowCount(len(st))
        for r, s in enumerate(st):
            vals = (str(r + 1), TYPE_TEXT.get(s.type, s.type), s.name, s.describe())
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    it.setForeground(QColor(theme.TEXT_FAINT))
                elif c == 3:
                    it.setForeground(QColor(theme.TEXT_DIM))
                self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.empty.setVisible(not st)
        self.table.setVisible(bool(st))
        if 0 <= select < len(st):
            self.table.selectRow(select)
        self._on_select()
        self._last_run_key = None
        self._update_waypoints()

    def _update_waypoints(self, steps=None):
        """3B'de programın tam yolu: her hareket adımı numaralı nokta (tablodaki satır numarası),
        önceki noktadan buna giden yol MoveJ'de eklem arası eğri, MoveL'de uçta düz çizgi.
        steps verilirse (canlı önizleme) programın yerine o liste çizilir."""
        if not hasattr(self, "viewer"):
            return                                       # kurulum sırasında: tablo görünümden önce dolar
        m = self.ctx.ctl.model
        pts, labels, segs, kinds = [], [], [], []
        prev = None
        for i, st in enumerate(self.program.steps if steps is None else steps):
            if st.type not in MOVE_TYPES:
                continue
            cur = np.asarray(st.angles, float)
            tcp = np.asarray(m.tcp(cur), float)
            if prev is None:
                seg = None
            elif st.type == "MOVE_L":
                seg = np.array([m.tcp(prev), tcp], float)
            else:
                seg = m.fk_many(np.linspace(prev, cur, 24))[1]
            pts.append(tcp)
            labels.append(str(i + 1))
            segs.append(seg)
            kinds.append(st.type)
            prev = cur
        self.viewer.set_waypoints(np.array(pts) if pts else None, labels, segs, kinds)

    # ------------------------------------------------------------ canlı önizleme
    def _schedule_live(self, *_):
        """Alan değişti: önizlemeyi kısa süre sonra tazele. Zamanlayıcı çalışırken gelenler birleşir,
        böylece ok tuşunu basılı tutunca ya da hızlı yazınca çizim en sık LIVE_PREVIEW_MS'de bir yapılır."""
        if not self._loading and not self._live_timer.isActive():
            self._live_timer.start()

    @staticmethod
    def _live_value(sp: QDoubleSpinBox) -> float:
        """Kutuda yazılmakta olan değer (Enter'a basılmadan). Yarım ya da geçersiz yazıda son geçerli değer."""
        text = sp.lineEdit().text()
        state = sp.validate(text, len(text))
        state = state[0] if isinstance(state, tuple) else state
        if state == QValidator.Acceptable:
            v = sp.valueFromText(sp.cleanText())
            return float(min(max(v, sp.minimum()), sp.maximum()))
        return float(sp.value())

    def live_angles(self) -> list:
        """Düzenleyicideki eklem açıları (°), yazılmakta olan değer dahil."""
        return [round(self._live_value(sp), 3) for sp in self.e_ang]

    def _live_preview(self):
        """Seçili hareket adımını alanlardaki değerlerle önizle: hayalet kol, numaralı nokta ve ona giren/çıkan
        yol. Programın kendisine dokunmaz (geçici kopya çizilir); robota komut gitmez."""
        if self._loading or self.viewer.preview_active:
            return
        i = self._sel()
        if i < 0 or self.program.steps[i].type not in MOVE_TYPES or self.editor.currentIndex() != 1:
            return
        ang = self.live_angles()
        self.viewer.set_ghost(ang)
        steps = list(self.program.steps)
        st = copy.copy(steps[i])
        st.angles = ang
        st.type = MOVE_TYPES[self.e_type.currentIndex()]
        steps[i] = st
        self._update_waypoints(steps)

    def _type_changed(self, idx: int):
        self.e_blend.setSuffix(" mm" if MOVE_TYPES[idx] == "MOVE_L" else " °")
        self._mark_editor_dirty()

    def _mark_editor_dirty(self, *_):
        if self._loading or self._ed_dirty:
            return
        self._ed_dirty = True
        self.ed_card.set_title_suffix("· uygulanmadı")

    def _clear_editor_dirty(self):
        self._ed_dirty = False
        self.ed_card.set_title_suffix("")

    def _on_select(self):
        if self.viewer.preview_active:
            return
        if self._ed_dirty:
            self.ctx.notify("warn", "Seçili adımdaki düzenleme uygulanmadı, atıldı (Uygula ile kaydedin)")
        self._clear_editor_dirty()
        self._loading = True
        try:
            self._load_selection()
        finally:
            self._loading = False
        # Uygulanmamış canlı önizleme atılır: ikiz kaydedilmiş programa döner.
        self._live_timer.stop()
        self._update_waypoints()

    def _load_selection(self):
        i = self._sel()
        if i < 0:
            self.editor.setCurrentIndex(0)
            self.viewer.set_ghost(None)
            return
        s = self.program.steps[i]
        if s.type in MOVE_TYPES:
            self.e_type.setCurrentIndex(MOVE_TYPES.index(s.type))
            self.editor.setCurrentIndex(1)
            self.e_name.setText(s.name)
            for sp, a in zip(self.e_ang, s.angles):
                sp.setValue(a)
            self.e_blend.setValue(s.blend)
            self.e_blend.setSuffix(" mm" if s.type == "MOVE_L" else " °")
            self.viewer.set_ghost(s.angles)
        elif s.type == "GRIPPER":
            self.editor.setCurrentIndex(3)
            self.g_name.setText(s.name)
            self.g_pct.setValue(s.grip)
            self.viewer.set_ghost(None)
        elif s.type == "J4":
            self.editor.setCurrentIndex(4)
            self.j_name.setText(s.name)
            self.j_deg.setValue(s.j4)
            self.viewer.set_ghost(None)
        else:
            self.editor.setCurrentIndex(2)
            self.w_name.setText(s.name)
            self.w_sec.setValue(s.seconds)
            self.viewer.set_ghost(None)

    # ------------------------------------------------------------ çalıştırma
    def _run(self):
        r = self.ctx.ctl.runner
        if r.active:
            return
        s = self.ctx.store.snapshot()
        chk = self.ctx.ctl.validator.check_move(s, s.angles)
        if not chk.ok:
            self.ctx.notify("warn", f"Program başlatılamaz: {chk.reason}")
            return
        mode = MODES[self.mode.currentIndex()][0]
        start = max(0, self._sel()) if mode == "step" else 0
        err = r.start(self.program, mode, start)
        if err:
            self.ctx.notify("warn", f"Program başlatılamaz: {err}")

    def resume_point(self):
        """Bu sayfadaki programa uyan devam noktası (program değiştiyse None)."""
        rp = self.ctx.ctl.runner.resume_point
        return rp if rp is not None and rp.matches(self.program) else None

    @staticmethod
    def recovery_text(s, rp, can_move: bool) -> str:
        """Kurtarma adımları: neyin hazır olduğu, sırayla."""
        def mark(ok, text):
            return ("✓ " if ok else "○ ") + text
        steps = [mark(s.connected, "bağlı"), mark(not s.latched, "CLEAR FAULT"), mark(s.enabled, "motorlar"),
                 mark(s.homed, "referans")]
        head = f"Adım {rp.index + 1}/{rp.total}'de kaldı ({rp.why})."
        return head + "  " + " · ".join(steps) + ("" if can_move else "  → sırayla tamamlayın")

    def _resume(self):
        r = self.ctx.ctl.runner
        rp = self.resume_point()
        if r.active or rp is None:
            return
        s = self.ctx.store.snapshot()
        chk = self.ctx.ctl.validator.check_move(s, s.angles)
        if not chk.ok:
            self.ctx.notify("warn", f"Devam edilemez: {chk.reason}")
            return
        step = self.program.steps[rp.index]
        how = {"MOVE_J": "MoveJ ile", "MOVE_L": "düz çizgide (MoveL)"}.get(step.type)
        move = (f"Kol bulunduğu yerden {how} adım {rp.index + 1}'in hedefine gidecek; yol ilk sefer "
                "bulunduğu yerden farklı olabilir. ") if how else ""
        if not self.ctx.confirm("Kaldığı yerden devam",
                                f"'{rp.name}' adım {rp.index + 1}/{rp.total}'den ({step.describe()}) devam edecek. "
                                f"{move}Önceki adımlar tekrar edilmez: gripper ve bilek oldukları yerde kalır. Devam?",
                                "Devam et"):
            return
        mode = MODES[self.mode.currentIndex()][0]
        err = r.start(self.program, mode, rp.index)
        if err:
            self.ctx.notify("warn", f"Devam edilemez: {err}")
        else:
            self.ctx.notify("info", f"Kaldığı yerden devam: adım {rp.index + 1}")

    def _check(self):
        """Programı mevcut pozdan başlayarak planla ve sorunları bildir."""
        if not self.program.steps:
            self.ctx.notify("warn", "Program boş")
            return
        s = self.ctx.store.snapshot()
        m = self.ctx.ctl.model
        start = list(s.angles) if (s.connected and s.homed) else list(m.home)
        issues = check_program(m, self.program.steps, start, s.speed_pct)
        dur = program_duration(m, self.program.steps, start, s.speed_pct)
        self._mark_check(issues)
        head = f"{len(self.program.steps)} adım, hız %{s.speed_pct} ile ~{dur:.1f} sn"
        if not issues:
            self.ctx.notify("ok", f"Program denetimi temiz: {head}")
        else:
            for it in issues:
                self.ctx.notify("error" if it.level == "error" else "warn", f"Adım {it.index + 1}: {it.text}")
            n_err = sum(1 for it in issues if it.level == "error")
            self.ctx.notify("warn" if not n_err else "error",
                            f"Denetim: {n_err} hata, {len(issues) - n_err} uyarı ({head}) — ayrıntı Olaylar sayfasında")
        if not (s.connected and s.homed):
            self.ctx.notify("info", "Denetim home pozundan başlatıldı (kol bağlı/referanslı değil)")

    def _mark_check(self, issues):
        """Denetim sonucu satırlara sırayla işlenir: tik (temiz), ünlem (uyarı), çarpı (hata)."""
        worst = {}
        for it in issues:
            if worst.get(it.index) != "error":
                worst[it.index] = it.level
        self.check_marks = {}
        for row in range(self.table.rowCount()):
            lvl = worst.get(row, "ok")
            self.check_marks[row] = lvl
            QTimer.singleShot(70 * row, lambda r=row, lv=lvl: self._set_check_icon(r, lv))

    def _set_check_icon(self, row: int, level: str):
        it = self.table.item(row, 0) if row < self.table.rowCount() else None
        if it is None or self.check_marks.get(row) != level:
            return
        name, col = {"ok": ("check", theme.OK_LED), "warn": ("warning", theme.WARN)}.get(
            level, ("cross", theme.ALARM_HI))
        it.setIcon(icons.icon(name, col, size=14))

    def _row_step(self, k: float):
        self._row_k = k
        row = self._row_idx
        if not (0 <= row < self.table.rowCount()):
            return
        bg = motion.mix(theme.ACCENT_DK, theme.ACCENT, 0.15 + 0.35 * k)
        for c in range(4):
            it = self.table.item(row, c)
            if it is not None:
                it.setBackground(bg)

    def step_fraction(self, s, state: str, idx: int) -> float:
        """Çalışan adımın ne kadarı bitti (0..1): hareket adımında eklem farkı, beklemede süre."""
        steps = self.program.steps
        if state == "IDLE" or not (0 <= idx < len(steps)):
            self._step_mark = None
            return 0.0
        st = steps[idx]
        if self._step_mark is None or self._step_mark[0] != idx:
            self._step_mark = (idx, time.monotonic(), list(s.angles), s.gripper, s.j4)
        _, t0, a0, g0, j0 = self._step_mark
        if st.type in ("MOVE_J", "MOVE_L") and st.angles:
            d0 = max(abs(a - b) for a, b in zip(a0, st.angles))
            d = max(abs(a - b) for a, b in zip(s.angles, st.angles))
            return 1.0 if d0 < 1e-6 else max(0.0, min(1.0, 1.0 - d / d0))
        if st.type == "WAIT":
            return 1.0 if st.seconds <= 0 else min(1.0, (time.monotonic() - t0) / st.seconds)
        if st.type == "GRIPPER" and g0 is not None and s.gripper is not None:
            d0 = abs(g0 - st.grip)
            return 1.0 if d0 < 0.5 else max(0.0, min(1.0, 1.0 - abs(s.gripper - st.grip) / d0))
        if st.type == "J4" and j0 is not None and s.j4 is not None:
            d0 = abs(j0 - st.j4)
            return 1.0 if d0 < 0.5 else max(0.0, min(1.0, 1.0 - abs(s.j4 - st.j4) / d0))
        return min(1.0, (time.monotonic() - t0) / 1.5)

    def _preview(self):
        """Kuru koşu: programı planla, yolu şerit olarak göster ve 3B ikizde oynat."""
        if self.viewer.preview_active:
            self.viewer.stop_preview(clear_path=True)
            self.b_preview.setText("Önizle")
            self.preview_requested.emit(False)
            return
        if not self.program.steps:
            self.ctx.notify("warn", "Program boş")
            return
        s = self.ctx.store.snapshot()
        m = self.ctx.ctl.model
        start = list(s.angles) if (s.connected and s.homed) else list(m.home)
        pv = program_preview(m, self.program.steps, start, s.speed_pct, m.obstacles)
        if pv.n < 2:
            self.ctx.notify("warn", "Önizlenecek hareket yok: " +
                            (pv.issues[0].text if pv.issues else "program hareket adımı içermiyor"))
            return
        hits = pv.tcp[list(pv.hits)] if pv.hits else None
        self.viewer.start_preview(pv.points, pv.dt_ms, pv.tcp, hits, loop=True)
        self.b_preview.setText("Önizlemeyi kapat")
        self.preview_requested.emit(True)
        n_err = sum(1 for i in pv.issues if i.level == "error")
        msg = f"Önizleme: {pv.n} nokta, ~{pv.duration:.1f} sn"
        if pv.hits:
            msg += f", {len(pv.hits)} noktada çarpışma"
        self.ctx.notify("error" if (pv.hits or n_err) else "ok", msg)
        for it in pv.issues:
            self.ctx.notify("error" if it.level == "error" else "warn", f"Adım {it.index + 1}: {it.text}")

    def _pause_resume(self):
        r = self.ctx.ctl.runner
        state = r.status()[0]
        if state == "RUNNING":
            r.pause()
        elif state == "PAUSED":
            r.resume()

    def on_shown(self, visible: bool):
        self.viewer.set_active(visible)
        if not visible and self.viewer.preview_active:
            self.viewer.stop_preview(clear_path=True)
            self.b_preview.setText("Önizle")
            self.preview_requested.emit(False)

    def set_model(self, model):
        self.viewer.set_model(model)
        self._update_waypoints()

    def refresh(self, s):
        r = self.ctx.ctl.runner
        state, idx, cycles, mode = r.status()
        active = state != "IDLE"
        auto = self.ctx.ctl.auto                     # Otomatik mod: yalnız çalıştırma, düzenleme kilitli
        edit_lock = active or auto
        can_move = self.ctx.ctl.validator.check_move(s, s.angles).ok
        self.b_run.setEnabled(not active and can_move and bool(self.program.steps))
        self.b_pause.setEnabled(active)
        paused = state == "PAUSED"
        if getattr(self, "_pause_shown", None) != paused:      # her karede ikon kurmak düğmeyi sürekli boyatıyordu
            self._pause_shown = paused
            self.b_pause.setText("Devam" if paused else "Duraklat")
            self.b_pause.setIcon(icons.icon("play" if paused else "pause", theme.TEXT_DIM))
        self.b_abort.setEnabled(active)
        rp = None if active else self.resume_point()
        self.resume_row.setVisible(rp is not None)
        if rp is not None:
            txt = self.recovery_text(s, rp, can_move)
            if self.lbl_resume.text() != txt:
                self.lbl_resume.setText(txt)
            self.b_resume.setEnabled(can_move)
        for b in (self.b_wait, self.b_grip, self.b_j4, self.b_up, self.b_down, self.b_del):
            b.setEnabled(not edit_lock)
        if self.name_edit.isReadOnly() != auto:
            self.name_edit.setReadOnly(auto)
        self.b_check.setEnabled(not active and bool(self.program.steps))
        self.b_preview.setEnabled(bool(self.program.steps) or self.viewer.preview_active)
        if active and self.viewer.preview_active:        # program gerçekten koşuyor: önizleme kapanır
            self.viewer.stop_preview(clear_path=True)
            self.b_preview.setText("Önizle")
            self.preview_requested.emit(False)
        hist_key = (edit_lock, self.history.can_undo, self.history.can_redo,
                    self.history.undo_label, self.history.redo_label)
        if hist_key != self._last_hist_key:
            self._last_hist_key = hist_key
            self.b_undo.setEnabled(not edit_lock and self.history.can_undo)
            self.b_redo.setEnabled(not edit_lock and self.history.can_redo)
            self.b_undo.setToolTip(f"Geri al: {self.history.undo_label}  (Ctrl+Z)"
                                   if self.history.can_undo else "Geri alınacak bir şey yok  (Ctrl+Z)")
            self.b_redo.setToolTip(f"Yinele: {self.history.redo_label}  (Ctrl+Y)"
                                   if self.history.can_redo else "Yinelenecek bir şey yok  (Ctrl+Y)")
        self.b_teach.setEnabled(not edit_lock and s.connected and s.homed and not s.tlm_stale)
        self.b_retouch.setEnabled(not edit_lock and s.connected and s.homed)
        self.b_apply.setEnabled(not edit_lock and self._sel() >= 0)
        set_role(self.b_apply, "primary" if self._ed_dirty else "")
        self.b_goto.setEnabled(not edit_lock and can_move)
        self.mode.setEnabled(not active)

        # adım şeridi, toplam halka ve çalışan satırın nabzı (v1.13)
        n_steps = len(self.program.steps)
        if active and n_steps:
            frac = self.step_fraction(s, state, idx)
            self.strip.set_progress(n_steps, idx, frac, paused=state == "PAUSED")
            self.strip.show()
            self.run_ring.show()
            self.run_ring.setValue(int(round(100 * self.strip.total())))
            self.run_ring.setPaused(state == "PAUSED")
        else:
            self.step_fraction(s, "IDLE", -1)
            self.strip.hide()
            self.run_ring.hide()
        if state == "RUNNING":
            self._row_idx = idx
            if self._row_pulse.state() != QVariantAnimation.Running:
                self._row_pulse.start()
        elif self._row_pulse.state() == QVariantAnimation.Running:
            self._row_pulse.stop()
            self._row_idx = -1
            self._last_run_key = None               # satır zeminleri aşağıda yeniden kurulsun

        key = (state, idx, cycles)
        if key != self._last_run_key:
            self._last_run_key = key
            n = len(self.program.steps)
            if state == "IDLE":
                txt = f"{n} adım · {self._title()}" + (" · kaydedilmemiş değişiklik" if self.dirty else "")
            else:
                st = self.program.steps[idx] if idx < n else None
                lbl = {"RUNNING": "Çalışıyor", "PAUSED": "Duraklatıldı"}[state]
                txt = (f"<b style='color:{theme.ACCENT if state == 'RUNNING' else theme.WARN}'>{lbl}</b> · "
                       f"adım {idx + 1}/{n}" + (f" · {st.name}" if st else "") +
                       (f" · tur {cycles + 1}" if mode == "loop" else ""))
            self.run_status.setText(txt)
            self.viewer.set_active_waypoint(str(idx + 1) if active else None)
            bg = QColor(theme.ACCENT_DK)
            for row in range(self.table.rowCount()):
                here = active and row == idx
                for c in range(4):
                    it = self.table.item(row, c)
                    if not it:
                        continue
                    f = it.font()
                    f.setBold(here)
                    it.setFont(f)
                    it.setBackground(bg if here else QColor(0, 0, 0, 0))
                    if c == 0:
                        it.setText(("▶ " if here else "") + str(row + 1))
        self.viewer.set_tool(s.j4, s.gripper, s.j5, s.j6)
        self.viewer.set_angles(s.angles, s.connected, s.homed)

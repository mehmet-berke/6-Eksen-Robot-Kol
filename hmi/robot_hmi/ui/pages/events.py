"""Olaylar sayfası: kilitli alarmlar (öncelik, neden, çözüm), olay geçmişi, seri konsol, alarm kodları."""
from __future__ import annotations

import csv
import io
import os
import time

from PySide6.QtCore import QEasingCurve, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton, QSplitter, QTabWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import faults
from ...kinematics import atomic_write_text
from ...report import build_report, report_dir, save_report
from .. import icons, motion, theme
from ..widgets import Card, badge, label
from .base import Ctx, Page

# Tür yalnızca renkle değil, işaretle de ayrılır (renk körlüğü ve siyah-beyaz çıktı).
LEVEL = {"info": ("·  Bilgi", theme.TEXT_DIM), "ok": ("✓  Tamam", theme.OK_LED),
         "warn": ("⚠  Uyarı", theme.WARN), "error": ("✕  Hata", theme.ALARM_HI)}
# Alarm önceliği: işaret + renk (kritik kilitler, uyarı kilitlemez)
PRIO = {"kritik": ("✕  KRİTİK", theme.ALARM_HI), "uyarı": ("⚠  UYARI", theme.WARN),
        "bilgi": ("·  BİLGİ", theme.TEXT_DIM)}


# Olay geçmişi filtresi: (menü adı, tür anahtarları); None = hepsi
LEVEL_FILTERS = (("Tümü", None), ("Hata", ("error",)), ("Uyarı", ("warn",)),
                 ("Hata + uyarı", ("error", "warn")), ("Tamam", ("ok",)), ("Bilgi", ("info",)))
LEVEL_CSV = {"info": "Bilgi", "ok": "Tamam", "warn": "Uyarı", "error": "Hata"}


def filter_events(events, levels=None, query: str = "") -> list:
    """Olay geçmişini türe ve metne göre süzer (büyük/küçük harf ve Türkçe İ/ı farkı gözetmez)."""
    q = fold(query.strip())
    return [e for e in events
            if (levels is None or e.level in levels) and (not q or q in fold(e.text))]


def fold(text: str) -> str:
    """Arama için harf katlama: 'İ'.lower() Python'da 'i̇' olur, Türkçe I/ı da eşlensin."""
    return text.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")


def events_csv(events) -> str:
    """Olayları Excel'in Türkçe ayarında doğrudan açılan CSV'ye çevirir (; ayraç, UTF-8 BOM)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Tarih", "Saat", "Tür", "Mesaj"])
    for e in events:
        lt = time.localtime(e.ts)
        w.writerow([time.strftime("%Y-%m-%d", lt), time.strftime("%H:%M:%S", lt),
                    LEVEL_CSV.get(e.level, e.level), e.text])
    return "\ufeff" + buf.getvalue()


def alarm_lines(code: str, text: str, ts: float | None = None) -> str:
    """Aktif alarm satırı: öncelik + kod + ne oldu, altında neden olabilir ve ne yapmalı."""
    prio, _ = PRIO.get(faults.priority(code), PRIO["kritik"])
    when = f"   {time.strftime('%H:%M:%S', time.localtime(ts))}" if ts else ""
    lines = [f"{prio}{when}   {text}"]
    cause, rem = faults.cause(code), faults.remedy(code)
    if cause:
        lines.append(f"     Neden olabilir: {cause}")
    if rem:
        lines.append(f"     Ne yapmalı: {rem}")
    return "\n".join(lines)


class EventsPage(Page):
    def __init__(self, ctx: Ctx):
        super().__init__(ctx)
        self.header("Olaylar", "Alarmlar, olay geçmişi ve ham seri trafik.")
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(4)
        split.setChildrenCollapsible(False)
        self.root.addWidget(split, 1)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(theme.SPACE_1)
        a = Card("Aktif alarmlar · kilitli")
        self.b_clear = QPushButton("CLEAR FAULT")
        self.b_clear.setObjectName("reset")              # IEC 60073: kırmızı yalnız acil durum, reset mavi
        self.b_clear.setToolTip("Kilitli alarmı temizler. Sebebi gidermeden temizlemek alarmı geri getirir.")
        self.b_clear.clicked.connect(lambda: self.ctx.report(self.ctx.ctl.clear_fault()))
        self.alarm_badge = badge("0", "ok")
        a.add_header_widget(self.alarm_badge)
        a.add_header_widget(self.b_clear)
        self.alarms = QListWidget()
        self.alarms.setWordWrap(True)
        self.alarms.setMinimumHeight(96)
        self.alarms.setMaximumHeight(260)
        a.body.addWidget(self.alarms)
        ll.addWidget(a)
        e = Card("Olay geçmişi")
        self.b_report = QPushButton("Markdown rapor")
        self.b_report.setIcon(icons.icon("file", theme.TEXT_DIM))
        self.b_report.setToolTip("Sürüm, durum, kinematik model ve olay geçmişini tek dosyaya yazar "
                                 "(sorun bildirirken bunu gönderin)")
        self.b_report.clicked.connect(self.save_report)
        self.b_csv = QPushButton("CSV")
        self.b_csv.setIcon(icons.icon("save", theme.TEXT_DIM))
        self.b_csv.setToolTip("Süzülen olayları Excel'de açılan CSV dosyasına yazar (reports klasörü)")
        self.b_csv.clicked.connect(self.save_csv)
        e.add_header_widget(self.b_csv)
        e.add_header_widget(self.b_report)
        fr = QHBoxLayout()
        fr.setSpacing(theme.SPACE_1)
        self.cb_level = QComboBox()
        self.cb_level.setAccessibleName("Olay türü süzgeci")
        for text, levels in LEVEL_FILTERS:
            self.cb_level.addItem(text, levels)
        self.cb_level.currentIndexChanged.connect(self._refilter)
        self.ed_search = QLineEdit()
        self.ed_search.setAccessibleName("Olaylarda ara")
        self.ed_search.setPlaceholderText("Ara: kod, eklem, mesaj…")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._refilter)
        self.lbl_count = label("0 olay", "faint")
        fr.addWidget(self.cb_level)
        fr.addWidget(self.ed_search, 1)
        fr.addWidget(self.lbl_count)
        e.body.addLayout(fr)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["SAAT", "TÜR", "MESAJ"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setDefaultSectionSize(26)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        e.body.addWidget(self.table, 1)
        ll.addWidget(e, 1)
        split.addWidget(left)

        c = Card("Seri konsol")
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setAccessibleName("Seri konsol çıktısı")
        self.console.setCenterOnScroll(True)
        self.console.setMaximumBlockCount(1500)
        c.body.addWidget(self.console, 1)
        row = QHBoxLayout()
        self.cmd = QLineEdit()
        self.cmd.setAccessibleName("Seri komut")
        self.cmd.setPlaceholderText("Komut: STAT · SPEED 50 · MOVEJ 10 0 0 · EN 1 …  (Enter)")
        self.cmd.returnPressed.connect(self._send)
        row.addWidget(self.cmd, 1)
        c.body.addLayout(row)
        c.body.addWidget(label("Hareket komutları da Safety Gate'ten geçer. JOG yalnızca panelden (dead-man).",
                               "faint", wrap=True))
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(c, "Seri konsol")
        self.tabs.addTab(self._build_catalog(), "Alarm kodları")
        split.addWidget(self.tabs)
        split.setSizes([560, 520])

        self._log_count = 0
        self._ev_seen = 0
        self._ev_key = None
        self._alarm_key = None

    def _build_catalog(self) -> Card:
        """Her alarm/uyarı kodu: öncelik, ne oldu, neden olabilir, ne yapmalı (alarm yokken de okunur)."""
        k = Card("Alarm kodları · neden ve çözüm")
        k.body.addWidget(label("Kritik alarm hareketi kilitler ve CLEAR FAULT ister; uyarı kilitlemez.",
                               "faint", wrap=True))
        rows = faults.all_faults()
        t = self.catalog = QTableWidget(len(rows), 5)
        t.setHorizontalHeaderLabels(["KOD", "ÖNCELİK", "NE OLDU", "NEDEN OLABİLİR", "NE YAPMALI"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.NoSelection)
        t.setShowGrid(False)
        t.setWordWrap(True)
        hh = t.horizontalHeader()
        for col in (0, 1):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        t.setColumnWidth(2, 150)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        for r, f in enumerate(rows):
            name, col = PRIO[f.priority]
            for c, v in enumerate((f.code, f"{name.split()[0]}  {f.priority.capitalize()}", f.title, f.cause, f.remedy)):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                if c == 1:
                    it.setForeground(QColor(col))
                elif c in (3, 4):
                    it.setForeground(QColor(theme.TEXT_DIM))
                t.setItem(r, c, it)
        t.resizeRowsToContents()
        k.body.addWidget(t, 1)
        return k

    def resizeEvent(self, ev):  # noqa: N802 (Qt adı)
        super().resizeEvent(ev)
        if hasattr(self, "catalog"):
            self.catalog.resizeRowsToContents()     # sarılan satırlar yeni genişliğe göre

    def save_report(self) -> str:
        """Olay geçmişi + durum + model → %APPDATA%\\RobotHMI\\reports\\rapor_<tarih>.md"""
        text = build_report(self.ctx.ctl.model, self.ctx.events.history(), self.ctx.store.snapshot())
        try:
            path = save_report(text)
        except OSError as exc:
            self.ctx.notify("error", f"Rapor yazılamadı: {exc}")
            return ""
        self.ctx.notify("ok", f"Rapor kaydedildi: {os.path.basename(path)} (reports klasörü)")
        motion.play_tick_icon(self.b_report, theme.OK_LED, restore=icons.icon("file", theme.TEXT_DIM))
        return path

    def _animate_new(self, n: int):
        """Yeni olay satırları üstten açılarak (yükseklik 0 → tam) girer ve 1 sn vurgulu kalır (v1.13)."""
        h = self.table.verticalHeader().defaultSectionSize()
        for r in range(n):
            self.table.setRowHeight(r, 0)

        def grow(k, n=n):
            for r in range(min(n, self.table.rowCount())):
                self.table.setRowHeight(r, max(1, int(h * k)))
                bg = QColor(theme.ACCENT)
                bg.setAlphaF(0.30 * (1.0 - k) + 0.0)
                for c in range(3):
                    it = self.table.item(r, c)
                    if it is not None:
                        it.setBackground(bg)

        def fade(k, n=n):
            for r in range(min(n, self.table.rowCount())):
                bg = QColor(theme.ACCENT)
                bg.setAlphaF(0.30 * (1.0 - k))
                for c in range(3):
                    it = self.table.item(r, c)
                    if it is not None:
                        it.setBackground(bg)

        old = getattr(self, "_row_anim", None)
        if old is not None:
            old.stop()
        a = motion.anim(self, 200, lambda k: grow(k) if k < 1.0 else grow(1.0))
        f = motion.anim(self, 1000, fade, ease=QEasingCurve.InQuad)
        a.finished.connect(f.start)
        self._row_anim = a
        self._row_fade = f
        a.start()

    @property
    def filter_levels(self):
        return self.cb_level.currentData()

    def visible_events(self) -> list:
        """Süzgeçten geçen olaylar, eskiden yeniye."""
        return filter_events(self.ctx.events.history(), self.filter_levels, self.ed_search.text())

    def _refilter(self, *_):
        self._ev_key = None
        self._fill_events(animate=False)

    def _fill_events(self, animate: bool = True):
        hist = self.ctx.events.history()
        key = (len(hist), hist[-1].ts if hist else 0.0, hist[-1].text if hist else "")
        if key == self._ev_key:
            return
        self._ev_key = key
        fresh = max(0, len(hist) - self._ev_seen)
        self._ev_seen = len(hist)
        shown = list(reversed(filter_events(hist, self.filter_levels, self.ed_search.text())))
        self.table.setRowCount(len(shown))
        for r, ev in enumerate(shown):
            name, col = LEVEL.get(ev.level, ("?", theme.TEXT_DIM))
            items = (time.strftime("%H:%M:%S", time.localtime(ev.ts)), name, ev.text)
            for c, v in enumerate(items):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setForeground(QColor(theme.TEXT_FAINT))
                    it.setToolTip(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ev.ts)))
                elif c == 1:
                    it.setForeground(QColor(col))
                elif c == 2:
                    it.setToolTip(v)
                self.table.setItem(r, c, it)
        filtered = self.filter_levels is not None or bool(self.ed_search.text().strip())
        self.lbl_count.setText(f"{len(shown)} / {len(hist)} olay" if filtered else f"{len(hist)} olay")
        self.b_csv.setEnabled(bool(shown))
        if animate and fresh and not filtered:
            self._animate_new(min(fresh, 5))

    def save_csv(self) -> str:
        """Süzülen olaylar -> %APPDATA%\\RobotHMI\\reports\\olaylar_<tarih>.csv (Excel'de doğrudan açılır)."""
        events = self.visible_events()
        if not events:
            self.ctx.notify("warn", "Yazılacak olay yok")
            return ""
        path = os.path.join(report_dir(), f"olaylar_{time.strftime('%Y%m%d_%H%M%S')}.csv")
        try:
            atomic_write_text(path, events_csv(events))
        except OSError as exc:
            self.ctx.notify("error", f"CSV yazılamadı: {exc}")
            return ""
        self.ctx.notify("ok", f"{len(events)} olay CSV'ye yazıldı: {os.path.basename(path)} (reports klasörü)")
        motion.play_tick_icon(self.b_csv, theme.OK_LED, restore=icons.icon("save", theme.TEXT_DIM))
        return path

    def _send(self):
        txt = self.cmd.text().strip()
        self.cmd.clear()
        from ...roles import SAFE_CONSOLE
        if txt and txt.split()[0].upper() not in SAFE_CONSOLE and not self.ctx.require_engineer("seri konsol"):
            return
        if txt:
            r = self.ctx.ctl.console(txt)
            if not r.ok and r.reason:
                self.ctx.notify("warn", r.reason)

    def pull(self, s):
        """Görünür olmasa da çağrılır: konsol ve olay geçmişi kaçırılmasın."""
        self._log_count, lines = self.ctx.log.since(self._log_count)
        if lines:
            self.console.appendPlainText("\n".join(lines))
        self._fill_events()
        key = tuple((a.code, a.text) for a in s.alarms)
        if key != self._alarm_key:
            self._alarm_key = key
            self.alarms.clear()
            if s.alarms:
                order = {p: i for i, p in enumerate(faults.PRIORITY_ORDER)}
                for a in sorted(s.alarms, key=lambda a: (order.get(faults.priority(a.code), 0), -a.ts)):
                    it = QListWidgetItem(alarm_lines(a.code, a.text, a.ts))
                    it.setForeground(QColor(PRIO.get(faults.priority(a.code), PRIO["kritik"])[1]))
                    self.alarms.addItem(it)
            else:
                it = QListWidgetItem("Aktif alarm yok")
                it.setForeground(QColor(theme.TEXT_FAINT))
                it.setFlags(Qt.NoItemFlags)
                self.alarms.addItem(it)
        n = len(s.alarms)
        self.alarm_badge.setText(str(n))
        self.alarm_badge.setObjectName("badge_warn" if n else "badge_ok")
        st = self.alarm_badge.style()
        st.unpolish(self.alarm_badge)
        st.polish(self.alarm_badge)
        self.b_clear.setEnabled(s.connected and s.latched)

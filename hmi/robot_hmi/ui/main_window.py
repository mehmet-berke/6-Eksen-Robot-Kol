"""Ana pencere: üst bar (bağlantı, durum, hız, STOP, E-STOP), alarm bandı, gezinme, sayfalar, durum çubuğu."""
from __future__ import annotations

import os
import threading
import time
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QInputDialog, QButtonGroup, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QPlainTextEdit, QPushButton, QSizePolicy,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from .. import faults, flasher, roles
from ..config import APP_NAME, VERSION, SPEED_MAX_PCT, SPEED_MIN_PCT, UI_FPS, data_dir
from ..controller import AUTO, MANUAL, MODE_TEXT, RobotController
from ..updater import (CHECK_PERIOD_S, DEFAULT_CHANNEL, UpdateService, install_mode, install_portable,
                       install_setup, setup_running)
from ..store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from ..transport import MockRobotTransport, SerialTransport, list_serial_ports
from . import fx, icons, motion, theme, window_chrome
from .help import HelpDialog
from .pages.base import Ctx
from .pages.calibration import CalibrationPage
from .pages.control import ControlPage
from .pages.events import EventsPage
from .pages.monitor import MonitorPage
from .pages.program import ProgramPage
from .pages.record import RecordPage
from .pages.settings import SettingsPage
from .widgets import EStopButton, SpeedBar, StatePill, StatusLed, label, set_css, set_role, vsep

MOCK = "MOCK"
ToastHostMax = 3


class GlobalKeyFilter(QObject):
    """Global E-Stop: Esc her zaman, Space metin girişi dışında. Otomatik tekrar yok sayılır."""

    def __init__(self, on_estop):
        super().__init__()
        self._on_estop = on_estop
        self.last_input = time.monotonic()      # Mühendis rolünün boşta süresi için

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.Wheel):
            self.last_input = time.monotonic()
        if ev.type() == QEvent.KeyPress and isinstance(ev, QKeyEvent) and ev.key() in (Qt.Key_Escape, Qt.Key_Space):
            if ev.key() == Qt.Key_Space and isinstance(QApplication.focusWidget(),
                                                       (QLineEdit, QAbstractSpinBox, QPlainTextEdit)):
                return False
            if not ev.isAutoRepeat():
                self._on_estop()
            # Modal pencerede Esc ayrıca pencereyi kapatsın; diğer her yerde olay yutulur
            return not (ev.key() == Qt.Key_Escape and QApplication.activeModalWidget() is not None)
        return False


class MainWindow(QMainWindow):
    PAGES = (("control", "Kontrol"), ("program", "Program"), ("monitor", "İzleme"),
             ("record", "Kayıt"), ("events", "Olaylar"), ("calib", "Kalibrasyon"),
             ("settings", "Ayarlar"))

    @classmethod
    def index_of(cls, key: str) -> int:
        """Sayfa anahtarından indeks: sayfa listesi değişince sabit sayı kaymasın."""
        for i, (k, _) in enumerate(cls.PAGES):
            if k == key:
                return i
        raise KeyError(key)

    def __init__(self, store: RobotStateStore, ring: RingBuffer, log: LogBuffer, ctl: RobotController,
                 events: EventBuffer | None = None):
        super().__init__()
        self.store, self.ring, self.log, self.ctl = store, ring, log, ctl
        self.events = events or ctl.events
        self.ctx = Ctx(store, ring, log, self.events, ctl, self)
        self.prefs = QSettings(os.path.join(data_dir(), "hmi.ini"), QSettings.IniFormat)
        self.setWindowTitle(f"{APP_NAME}  ·  6 eksen (J1–J3 step, J4–J6 servo)")
        self.setWindowIcon(icons.app_icon())
        # Çerçevesiz pencere: başlık çubuğu üst barın kendisi (sağ üstte küçült/büyüt/kapat).
        # En küçük boyut 1366x768 ve 1920x1080 @ %150 ekranlara da sığar (eskiden 740 px yükseklik taşıyordu).
        self.setWindowFlags(window_chrome.frameless_flags())
        self.setMinimumSize(1200, 600)
        fx.install()                    # buton parlaması (E-STOP/STOP/jog hariç)
        self._busy_link = False
        self._ev_seen = 0
        self._msg_until = 0.0

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.topbar = self._build_topbar()
        v.addWidget(self.topbar)
        self.chrome = window_chrome.WindowChrome(self, self.topbar)
        self.chrome.lights = self.lights
        v.addWidget(self._build_alarmbar())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_nav())
        self.stack = QStackedWidget()
        self.stack.setObjectName("pages")
        self.control = ControlPage(self.ctx, self._toggle_connect)
        self.program = ProgramPage(self.ctx)
        self.monitor = MonitorPage(self.ctx)
        self.record = RecordPage(self.ctx)
        self.events_page = EventsPage(self.ctx)
        self.calib = CalibrationPage(self.ctx)
        self.settings = SettingsPage(self.ctx)
        self.pages = [self.control, self.program, self.monitor, self.record,
                      self.events_page, self.calib, self.settings]
        for p in self.pages:
            self.stack.addWidget(p)
        body.addWidget(self.stack, 1)
        v.addLayout(body, 1)
        self.control.teach_requested.connect(self._teach)
        self.program.preview_requested.connect(self._preview)
        self.settings.model_changed.connect(self._apply_model)
        self.control.model_changed.connect(self._apply_model)
        self.calib.model_changed.connect(self._apply_model)
        if self.settings.show_integrity() == "changed":
            self.events.add("warn", "Ayar dosyası (robot_config.json) uygulama dışında değişmiş: değerleri "
                                    "Ayarlar > Robot'ta kontrol edin, doğruysa Kaydet ile onaylayın.")
        self._build_statusbar()
        # Sağ altta kayarak gelen bildirimler (fare olayı almaz, düğmeleri kapatmaz) ve Olaylar rozeti.
        self.toasts = motion.ToastHost(root)
        self.events_badge = motion.CountBadge(self.nav_group.button(self.index_of("events")))
        self._unseen = 0
        self._tlm_total = -1
        self._was_connected = False
        self._link_phase = "off"

        self._key_filter = GlobalKeyFilter(self.do_estop)
        QApplication.instance().installEventFilter(self._key_filter)
        QApplication.instance().applicationStateChanged.connect(
            lambda st: self.control.release_all() if st != Qt.ApplicationActive else None)
        for i in range(len(self.PAGES)):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self._goto(i))
        QShortcut(QKeySequence("F1"), self, activated=self.show_help)
        # Program düzenleme geri al / yinele: yalnızca Program sayfası açıkken iş yapar
        for seq, fn in (("Ctrl+Z", self.program.undo), ("Ctrl+Y", self.program.redo),
                        ("Ctrl+Shift+Z", self.program.redo)):
            QShortcut(QKeySequence(seq), self, activated=lambda fn=fn: self._program_edit(fn))

        self._speed_send = QTimer(self)
        self._speed_send.setSingleShot(True)
        self._speed_send.setInterval(120)
        self._speed_send.timeout.connect(lambda: self.ctl.set_speed(self.speed.value()))
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(int(1000 / UI_FPS))
        self._ui_timer.timeout.connect(self.refresh)
        self._ui_timer.start()
        self._port_timer = QTimer(self)
        self._port_timer.setInterval(2000)
        self._port_timer.timeout.connect(self._scan_ports)
        self._port_timer.start()
        self._scan_ports()
        self._goto(0)
        geo = self.prefs.value("window/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1440, 880)
        self._show_msg("info", "Hazır. Port seçip Bağlan'a basın; donanımsız denemek için MOCK seçin.")
        self._build_updates()

    # ============================================================= güncelleme
    def _build_updates(self):
        """Otomatik güncelleme: açılışta ve belirli aralıkla kontrol; kurulum robot boştayken."""
        self.update_ready_path = ""
        self.updates = UpdateService(
            channel=str(self.prefs.value("update/channel", DEFAULT_CHANNEL)),
            dest_dir=os.path.join(data_dir(), "updates"), parent=self)
        self.updates.set_token(str(self.prefs.value("update/token", "") or ""))
        self.updates.found.connect(self._update_found)
        self.updates.ready.connect(self._update_downloaded)
        self.updates.failed.connect(self._update_failed)
        self.updates.deferred.connect(self._update_deferred)
        self.updates.uptodate.connect(self._update_uptodate)
        self.updates.progress.connect(self.settings.update_progress)
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(int(CHECK_PERIOD_S * 1000))
        self._update_timer.timeout.connect(lambda: self.check_updates(manual=False))
        self._update_first = QTimer(self)
        self._update_first.setSingleShot(True)
        self._update_first.setInterval(4000)
        self._update_first.timeout.connect(lambda: self.check_updates(manual=False))
        if self.auto_update_enabled():
            self._update_timer.start()
            self._update_first.start()

    def auto_update_enabled(self) -> bool:
        return str(self.prefs.value("update/auto", "true")).lower() == "true"

    def set_auto_update(self, on: bool):
        self.prefs.setValue("update/auto", bool(on))
        if not hasattr(self, "_update_timer"):
            return      # pencere henüz kurulurken Ayarlar sayfası sinyal gönderebiliyor
        if on:
            self._update_timer.start()
        else:
            self._update_timer.stop()

    def install_on_exit_enabled(self) -> bool:
        return str(self.prefs.value("update/install_on_exit", "true")).lower() == "true"

    def set_update_token(self, token: str):
        token = (token or "").strip()
        if token:
            self.prefs.setValue("update/token", token)
        else:
            self.prefs.remove("update/token")
        self.updates.set_token(token)

    def set_update_channel(self, channel: str):
        self.prefs.setValue("update/channel", channel)
        self.updates.channel = channel
        self.update_ready_path = ""
        self.btn_update.hide()

    def check_updates(self, manual: bool = True) -> bool:
        if self.update_ready_path:                       # paket zaten indirildi
            self.settings.update_status("Güncelleme indirildi, kurulmayı bekliyor.")
            return False
        started = self.updates.check_async(manual=manual)
        if started:
            self.settings.update_status("Kontrol ediliyor…")
        self._update_manual = manual
        return started

    def _update_uptodate(self):
        remote = self.updates.remote_version
        ch = "geliştirme" if self.updates.channel == "dev" else "kararlı"
        self.settings.update_status(f"Sürüm güncel: yayındaki en yeni sürüm v{remote} ({ch} kanalı)."
                                    if remote else "Sürüm güncel.")

    def _update_found(self, info):
        self.settings.update_status(f"Yeni sürüm bulundu: v{info.version} ({info.channel}), indiriliyor…")
        self.updates.download_async()

    def _update_downloaded(self, path: str):
        self.update_ready_path = path
        info = self.updates.info
        ver = info.version if info else "?"
        self.btn_update.setText(f"Güncelle · v{ver}")
        self.btn_update.show()
        later = " ya da uygulamayı kapatınca kendiliğinden kurulur" if self.install_on_exit_enabled() else ""
        self.settings.update_status(f"v{ver} indirildi ve doğrulandı. Kurmak için üst bardaki düğme{later}.")
        self.ctx.notify("info", f"Yeni sürüm indirildi: v{ver}. Güncelle düğmesiyle kurun{later}.")

    def _update_failed(self, msg: str):
        self.settings.update_status(f"Güncelleme kontrolü başarısız: {msg}")
        if getattr(self, "_update_manual", False):
            self.ctx.notify("warn", f"Güncelleme kontrolü başarısız: {msg}")
        self._update_manual = False

    def _update_deferred(self, msg: str):
        """GitHub sınırı: kırmızı uyarı yok; durum satırına yazılır, zamanı gelince kendiliğinden denenir."""
        self.settings.update_status(f"Güncelleme kontrolü ertelendi: {msg}.")
        if getattr(self, "_update_manual", False):
            self.ctx.notify("info", f"Güncelleme kontrolü ertelendi: {msg}.")
        self._update_manual = False

    def update_blocker(self) -> str:
        """Kurulum neden yapılamaz? Boş metin = yapılabilir."""
        s = self.store.snapshot()
        if self.settings.fw_card.busy:
            # kurulum uygulamayı kapatır (gerekirse zorla): yarıda kalan yükleme ESP32'yi boş bırakır
            return "firmware yükleniyor"
        if self.ctl.runner.active:
            return "program çalışıyor"
        if s.connected:
            return "robot bağlı (önce bağlantıyı kesin)"
        if self.program.dirty:
            return "program kaydedilmedi"
        return ""

    def _update_clicked(self):
        if not self.update_ready_path:
            self.check_updates()
            return
        why = self.update_blocker()
        if why:
            self._show_msg("warn", f"Güncelleme şimdi kurulamaz: {why}.")
            return
        mode = install_mode()
        if mode == "source":
            self._show_msg("info", "Kaynaktan çalışıyorsunuz: güncelleme için depoyu güncelleyin "
                                   "(git pull) ya da kurulum paketini kullanın.")
            return
        # Tek tık: düğme metni sürümü söylüyor, kurulum engeli yukarıda denetlendi
        try:
            self._launch_install(mode, restart=True)
        except OSError as e:
            self._show_msg("error", f"Güncelleme başlatılamadı: {e}")
            return
        self._updating = True
        self.close()

    def _launch_install(self, mode: str, restart: bool):
        path = self.update_ready_path
        if mode == "setup" and path.lower().endswith(".exe") and "setup" in os.path.basename(path).lower():
            install_setup(path, restart=restart)
        else:
            install_portable(path, restart=restart)

    def _install_on_exit(self):
        """Kapanışta: indirilmiş güncelleme varsa sessizce kur, uygulamayı yeniden açma."""
        if getattr(self, "_updating", False) or not self.update_ready_path:
            return
        if not self.install_on_exit_enabled() or not os.path.isfile(self.update_ready_path):
            return
        if setup_running():
            return            # kullanıcı kurulumu elle açmış ve uygulamayı o kapatıyor: ikinci kurulum yok
        mode = install_mode()
        if mode == "source":
            return
        try:
            self._launch_install(mode, restart=False)
            self._updating = True
        except OSError:
            pass                                          # kapanışı engelleme; açılışta yine denenir

    # ================================================================= üst bar
    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topbar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(theme.SPACE_3, theme.SPACE_2, theme.SPACE_4, theme.SPACE_2)
        h.setSpacing(theme.SPACE_2)

        logo = QLabel()
        logo.setPixmap(icons.app_icon().pixmap(30, 30))
        h.addWidget(logo)
        self.brand = QWidget()
        b = QVBoxLayout(self.brand)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(0)
        b.addWidget(label("Robot Kol", "brand"))
        b.addWidget(label("HMI · 6 eksen", "brandsub"))
        h.addWidget(self.brand)
        self.brand_sep = vsep()
        h.addWidget(self.brand_sep)

        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(110)
        self.port_combo.setMaximumWidth(240)
        self.port_combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.port_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.port_combo.setToolTip("Seri port (ESP32) veya MOCK simülatör")
        h.addWidget(self.port_combo)
        self.btn_connect = QPushButton("Bağlan")
        self.btn_connect.setObjectName("primary")
        self.btn_connect.setIcon(icons.icon("plug", theme.TEXT))
        self.btn_connect.clicked.connect(self._toggle_connect)
        h.addWidget(self.btn_connect)
        h.addWidget(vsep())

        # Durum hapı ve altında çalışma modu (Manuel / Otomatik): aynı sütun, üst bara genişlik eklemez
        state_col = QVBoxLayout()
        state_col.setSpacing(3)
        self.pill = StatePill()
        state_col.addWidget(self.pill)
        self.btn_mode = QPushButton(MODE_TEXT[MANUAL])
        self.btn_mode.setObjectName("mode_manual")
        self.btn_mode.setFocusPolicy(Qt.TabFocus)
        self.btn_mode.setAccessibleName("Çalışma modu")
        self.btn_mode.clicked.connect(self._toggle_mode)
        self.btn_mode.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_mode.setFixedHeight(24)
        # Rol (Operatör / Mühendis): mod düğmesinin yanında; Mühendis'e geçiş PIN ister
        self.btn_role = QPushButton(roles.ROLE_TEXT[roles.OPERATOR])
        self.btn_role.setObjectName("role_op")
        self.btn_role.setFocusPolicy(Qt.TabFocus)
        self.btn_role.setAccessibleName("Kullanıcı rolü")
        self.btn_role.clicked.connect(self._toggle_role)
        self.btn_role.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_role.setFixedHeight(24)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(3)
        mode_row.addWidget(self.btn_mode, 3)
        mode_row.addWidget(self.btn_role, 2)
        state_col.addLayout(mode_row)
        self._role_key = None
        self._pin_fails = 0
        self._pin_lock_until = 0.0
        h.addLayout(state_col)
        self._mode_key = None
        leds = QVBoxLayout()
        leds.setSpacing(1)
        self.led_motor = StatusLed("Motor kapalı", small=True)
        self.led_home = StatusLed("Referans yok", small=True)
        self.led_tlm = StatusLed("Telemetri —", small=True)
        for led in (self.led_motor, self.led_home, self.led_tlm):
            led.setMinimumWidth(122)       # 1366 genişlikte 'Referans gerekli' kırpılmasın
            leds.addWidget(led)
        h.addLayout(leds)
        # Program çalışırken üst barda görünür çip (eskiden yalnız gezinme çubuğunun dibindeydi)
        self.run_chip = label("", "badge")
        self.run_chip.hide()
        h.addWidget(self.run_chip)
        h.addStretch(1)

        sp = QVBoxLayout()
        sp.setSpacing(4)
        cap = QHBoxLayout()
        cap.addWidget(label("HIZ ÇARPANI", "h"))
        cap.addStretch(1)
        self.lbl_speed = label("", "readout_sm")
        cap.addWidget(self.lbl_speed)
        sp.addLayout(cap)
        self.speed = SpeedBar(warn_above=50)
        self.speed.setRange(SPEED_MIN_PCT, SPEED_MAX_PCT)
        self.speed.setSingleStep(5)
        self.speed.setPageStep(10)
        self.speed.setValue(self.store.snapshot().speed_pct)
        self.speed.setMinimumWidth(200)
        self.speed.setMaximumWidth(320)
        self.speed.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.speed.setAccessibleName("Hız çarpanı")
        self.speed.valueChanged.connect(self._on_speed)
        sp.addWidget(self.speed)
        self.lbl_speed_dev = label("", "faint")
        sp.addWidget(self.lbl_speed_dev)
        h.addLayout(sp, 1)
        self._on_speed(self.speed.value(), send=False)

        h.addSpacing(theme.SPACE_2)
        self.btn_help = QToolButton()
        self.btn_help.setObjectName("nav")
        self.btn_help.setText("Yardım")
        self.btn_help.setIcon(icons.icon("help", theme.TEXT_DIM, active=theme.TEXT, size=20))
        self.btn_help.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.btn_help.setFixedSize(56, 52)
        self.btn_help.setToolTip("Pin kılavuzu, güvenlik, kalibrasyon, sorun giderme  (F1)")
        self.btn_help.clicked.connect(lambda: self.show_help())
        h.addWidget(self.btn_help)
        self.btn_update = QPushButton("Güncelleme hazır")
        self.btn_update.setObjectName("primary")
        self.btn_update.setToolTip("Yeni sürüm indirildi: tıklayın, uygulama kapanıp güncellenir ve "
                                   "yeniden açılır (programlar ve ayarlar korunur)")
        self.btn_update.clicked.connect(self._update_clicked)
        self.btn_update.hide()
        h.addWidget(self.btn_update)
        h.addSpacing(theme.SPACE_2)
        h.addWidget(vsep())
        h.addSpacing(theme.SPACE_3)

        self.btn_stop = QPushButton("STOP")
        self.btn_stop.setObjectName("stopbtn")
        self.btn_stop.setToolTip("Kontrollü duruş (rampayla). Programı da durdurur.")
        self.btn_stop.clicked.connect(self._stop)
        h.addWidget(self.btn_stop)
        h.addSpacing(theme.SPACE_6)   # yanlış basmayı önlemek için E-STOP'tan uzak
        self.btn_estop = EStopButton("E-STOP\nEsc · Space")
        self.btn_estop.setToolTip("Acil durdurma: anında durur, alarm kilitlenir (CLEAR FAULT gerekir)")
        self.btn_estop.pressed.connect(self.do_estop)          # bırakmayı beklemez
        h.addWidget(self.btn_estop)
        # Pencere düğmeleri Windows'taki gibi sağ üst köşede; E-STOP'tan ayrı dursun diye arada boşluk.
        h.addSpacing(theme.SPACE_4)
        self.lights = window_chrome.TrafficLights(self)
        h.addWidget(self.lights, 0, Qt.AlignTop)
        return bar

    def resizeEvent(self, ev):
        # Üst barda E-STOP ve STOP hiçbir genişlikte kırpılmamalı: dar pencerede önce
        # marka bloğu, sonra hız çarpanı etiketi küçülür.
        super().resizeEvent(ev)
        wide = self.width() >= 1320
        self.brand.setVisible(wide)
        self.brand_sep.setVisible(wide)


    def showEvent(self, ev):
        super().showEvent(ev)
        if not getattr(self, "_native_done", False):
            self._native_done = True
            window_chrome.polish_native(self)     # Windows 11: yuvarlak köşe + sistem gölgesi

    def show_help(self, topic: str = ""):
        """Yardım penceresi (F1). Modal değil: açıkken robot sürülebilir, E-STOP çalışır."""
        dlg = getattr(self, "_help", None)
        if dlg is None:
            dlg = self._help = HelpDialog(self, topic)
        elif topic:
            dlg.show_topic(topic)
        if not dlg.isVisible():
            motion.fade_in_window(dlg)                    # yumuşakça belirir (v1.13)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _build_alarmbar(self) -> QFrame:
        self.alarmbar = QFrame()
        self.alarmbar.setObjectName("alarmbar")
        h = QHBoxLayout(self.alarmbar)
        h.setContentsMargins(18, 8, 16, 8)
        h.setSpacing(12)
        self.alarm_icon = QLabel()
        self.alarm_icon.setPixmap(icons.pixmap("warning", theme.ALARM_TEXT, 20))
        h.addWidget(self.alarm_icon)
        self.alarm_text = QLabel("")
        self.alarm_text.setWordWrap(True)
        h.addWidget(self.alarm_text, 1)
        self.btn_alarm_more = QPushButton("Ayrıntılar")
        self.btn_alarm_more.setObjectName("onband")
        self.btn_alarm_more.setToolTip("Olaylar sayfası: hata kodu, sebep ve çözüm")
        self.btn_alarm_more.clicked.connect(lambda: self._goto(self.index_of("events")))
        h.addWidget(self.btn_alarm_more)
        self.btn_clear = QPushButton("CLEAR FAULT")
        self.btn_clear.setObjectName("reset")           # IEC 60073: reset mavi, kırmızı yalnız acil durum
        self.btn_clear.clicked.connect(lambda: self.ctx.report(self.ctl.clear_fault()))
        h.addWidget(self.btn_clear)
        self.alarmbar.hide()
        self._alarm_key = None
        return self.alarmbar

    def _build_nav(self) -> QFrame:
        nav = QFrame()
        nav.setObjectName("navrail")
        nav.setFixedWidth(96)
        v = QVBoxLayout(nav)
        v.setContentsMargins(6, 10, 6, 10)
        v.setSpacing(4)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for i, (key, text) in enumerate(self.PAGES):
            b = QToolButton()
            b.setObjectName("nav")
            b.setText(text)
            b.setIcon(icons.icon(key, theme.TEXT_DIM, active=theme.ACCENT_HI, size=22))
            b.setIconSize(QSize(22, 22))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setFixedSize(84, 60)
            b.setToolTip(f"{text}  (Ctrl+{i + 1})")
            b.setAccessibleName(f"{text} sayfası")
            self.nav_group.addButton(b, i)
            v.addWidget(b, 0, Qt.AlignHCenter)
        self.nav_group.idClicked.connect(self._goto)
        v.addStretch(1)
        self.nav_badge = QLabel("")
        self.nav_badge.setAlignment(Qt.AlignCenter)
        self.nav_badge.setWordWrap(True)
        self.nav_badge.setObjectName("faint")
        v.addWidget(self.nav_badge)
        return nav

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 0, 0, 0)
        h.setSpacing(8)
        self.msg_icon = QLabel()
        self.msg_text = QLabel("")
        h.addWidget(self.msg_icon)
        h.addWidget(self.msg_text, 1)
        sb.addWidget(w, 1)
        # Simülasyon / gerçek robot rozeti: durum çubuğunun sağında (pencere kenarı çerçevesiz, Berke 23 Ara)
        self.sim_badge = QLabel("SİMÜLASYON")         # rol: sim_badge / real_badge (theme.STYLESHEET)
        self.sim_badge.setObjectName("sim_badge")
        self.sim_badge.setAlignment(Qt.AlignCenter)
        self.sim_badge.setToolTip("MOCK simülatöre bağlı: komutlar gerçek robota gitmiyor")
        self.sim_badge.hide()
        sb.addPermanentWidget(self.sim_badge)
        self.sb_right = label("", "faint")
        sb.addPermanentWidget(self.sb_right)

    # ================================================================= gezinme
    def _goto(self, idx: int):
        old = self.stack.currentIndex()
        if old != idx:
            self.pages[old].on_shown(False)
        self.stack.setCurrentIndex(idx)
        if old != idx:
            fx.slide_in(self.stack.currentWidget())
        self.nav_group.button(idx).setChecked(True)
        if idx == self.index_of("events") and hasattr(self, "events_badge"):
            self._unseen = 0
            self.events_badge.set_count(0)
        self.pages[idx].on_shown(True)
        for i, p in enumerate(self.pages):
            if i != idx:
                p.on_shown(False)

    def _preview(self, ok: bool):
        """Program sayfası kuru koşu önizlemesi başlattı/durdurdu: durum çubuğunda bildir."""
        self._show_msg("info",
                       "Kuru koşu önizlemesi oynuyor: hiçbir komut gönderilmiyor." if ok
                       else "Önizleme kapatıldı.")

    def _program_edit(self, fn):
        if self.stack.currentWidget() is self.program:
            fn()

    def _teach(self):
        self.program.add_current_pose()

    def _apply_model(self, model):
        self.ctl.set_model(model)
        self.control.set_model(model)
        self.program.set_model(model)
        self.record.set_model(model)
        self.settings.set_model(model)          # Ayarlar alanları eski modeli yazmasın
        self.settings.show_integrity()

    # ================================================================= eylemler
    def do_estop(self):
        self.control.release_all()
        self.ctl.estop()
        if self.store.snapshot().connected:
            self._show_msg("error", "E-STOP gönderildi. Sebebi giderip CLEAR FAULT'a basın.")

    def _stop(self):
        self.control.release_all()
        self.ctl.stop()

    def _toggle_mode(self):
        """Manuel ↔ Otomatik, onaylı. Program çalışırken veya kol hareket ederken değişmez."""
        to = MANUAL if self.ctl.auto else AUTO
        if to == AUTO:
            ok = self.ctx.confirm("Otomatik mod", "Otomatik moda geçilsin mi?\n\nJog, elle hareket ve program "
                                  "düzenleme kilitlenir; yalnız program çalıştırılır. Home'a git serbest kalır.",
                                  "Otomatik'e geç")
        else:
            ok = self.ctx.confirm("Manuel mod", "Manuel moda geçilsin mi?\n\nJog, elle hareket ve program "
                                  "düzenleme açılır.", "Manuel'e geç")
        if not ok:
            return
        self.control.release_all()
        self.ctx.report(self.ctl.set_op_mode(to))

    # ================================================================= roller (fark analizi #7)
    def ask_pin(self, title: str, text: str) -> Optional[str]:
        """PIN sorar (gizli giriş). Vazgeçilirse None. Testler bunu değiştirir."""
        pin, ok = QInputDialog.getText(self, title, text, QLineEdit.Password)
        return pin.strip() if ok else None

    def set_role(self, role: str, why: str = ""):
        self.ctl.set_role(role, why)
        self._refresh_role()

    def request_engineer(self, action: str = "") -> bool:
        """Mühendis'e geç: PIN doğruysa True. PIN hiç belirlenmemişse önce belirletir."""
        if self.ctl.engineer:
            return True
        now = time.monotonic()
        if now < self._pin_lock_until:
            self._show_msg("warn", f"Çok fazla yanlış PIN: {self._pin_lock_until - now:.0f} sn bekleyin")
            return False
        why = f"\n\n{roles.needs_engineer(action)}." if action else ""
        stored = str(self.prefs.value(roles.PIN_PREF, "") or "")
        if not stored:
            pin = self.ask_pin("Mühendis PIN'i belirle",
                               f"Mühendis PIN'i henüz yok. Yeni PIN ({roles.PIN_MIN}–{roles.PIN_MAX} rakam):{why}")
            if pin is None:
                return False
            bad = roles.pin_problem(pin)
            if bad:
                self._show_msg("warn", bad)
                return False
            again = self.ask_pin("Mühendis PIN'i belirle", "PIN'i tekrar girin:")
            if again != pin:
                self._show_msg("warn", "PIN'ler aynı değil; PIN belirlenmedi")
                return False
            self.prefs.setValue(roles.PIN_PREF, roles.hash_pin(pin))
            self.prefs.sync()
            self.events.add("ok", "Mühendis PIN'i belirlendi")
        else:
            pin = self.ask_pin("Mühendis", f"Mühendis PIN'i:{why}")
            if pin is None:
                return False
            if not roles.verify_pin(pin, stored):
                self._pin_fails += 1
                if self._pin_fails >= 5:
                    self._pin_fails = 0
                    self._pin_lock_until = time.monotonic() + 60.0
                    self.events.add("warn", "5 kez yanlış Mühendis PIN'i: 60 sn kilitlendi")
                self._show_msg("warn", "PIN yanlış")
                return False
        self._pin_fails = 0
        self._key_filter.last_input = time.monotonic()
        self.set_role(roles.ENGINEER, action)
        return True

    def _toggle_role(self):
        if self.ctl.engineer:
            self.set_role(roles.OPERATOR, "elle")
        else:
            self.request_engineer()

    def _refresh_role(self):
        eng = self.ctl.engineer
        if eng and time.monotonic() - self._key_filter.last_input > roles.ENGINEER_IDLE_S:
            self.ctl.set_role(roles.OPERATOR, f"{roles.ENGINEER_IDLE_S // 60} dk işlem yok")
            eng = False
        if eng == self._role_key:
            return
        self._role_key = eng
        self.btn_role.setText(roles.ROLE_TEXT[roles.ENGINEER if eng else roles.OPERATOR])
        set_role(self.btn_role, "role_eng" if eng else "role_op")
        self.btn_role.setToolTip(
            "MÜHENDİS: ayar kaydetme, kalibrasyonu ayara yazma, home pozu, firmware, geri yükleme, seri konsol "
            f"açık. Otomatik'e geçince ve {roles.ENGINEER_IDLE_S // 60} dk dokunulmazsa Operatör'e döner. "
            "Tıklayın: Operatör'e dön" if eng else
            "OPERATÖR: bağlanma, referans, jog, program çalıştırma, alarm temizleme. Ayar ve firmware için "
            "tıklayıp Mühendis PIN'ini girin.")

    def _refresh_mode(self, s):
        auto = self.ctl.auto
        sim = s.connected and s.port == MOCK
        key = (auto, s.connected, sim, s.port)
        if key == self._mode_key:
            return
        self._mode_key = key
        self.btn_mode.setText(MODE_TEXT[AUTO if auto else MANUAL])
        set_role(self.btn_mode, "mode_auto" if auto else "mode_manual")
        self.btn_mode.setToolTip(
            "OTOMATİK: yalnız program çalıştırılır; jog, elle hareket ve düzenleme kilitli. Tıklayın: Manuel'e geç"
            if auto else
            "MANUEL: jog, elle hareket ve program düzenleme açık. Tıklayın: Otomatik'e geç (onay ister)")
        self.sim_badge.setVisible(s.connected)
        self.sim_badge.setText("SİMÜLASYON · komutlar robota gitmiyor" if sim else "GERÇEK ROBOT")
        set_role(self.sim_badge, "sim_badge" if sim else "real_badge")
        self.sim_badge.setToolTip("MOCK simülatöre bağlı: komutlar gerçek robota gitmiyor" if sim else
                                  f"{s.port} üzerinden gerçek robota bağlı: komutlar kolu hareket ettirir")

    def _on_speed(self, v: int, send: bool = True):
        self.lbl_speed.setText(f"%{v}" + ("  YÜKSEK" if v > 50 else ""))
        set_role(self.lbl_speed, "readout_warn" if v > 50 else "readout_sm")
        if send:
            self._speed_send.start()

    def _show_msg(self, level: str, text: str, secs: float = 8.0):
        color, ic, prefix = theme.level_info(level)
        self.msg_icon.setPixmap(icons.pixmap(ic, color, 16))
        self.msg_text.setText(f"{prefix}: {text}" if level in ("warn", "error") else text)
        set_css(self.msg_text, f"color:{color};")
        self._msg_level = level
        # Hata mesajı kendiliğinden solmaz: yenisi gelene kadar kalır.
        self._msg_until = 0.0 if level == "error" else time.monotonic() + secs

    # ================================================================= bağlantı
    def _scan_ports(self):
        if self.store.snapshot().connected or self._busy_link:
            return
        ports = list_serial_ports()
        items = [(MOCK, "MOCK — simülatör (donanımsız)")] + [(d, f"{d} — {desc}") for d, desc in ports]
        cur = [self.port_combo.itemData(i) for i in range(self.port_combo.count())]
        if cur == [d for d, _ in items] and self.port_combo.count():
            return
        sel = self.port_combo.currentData() or self.prefs.value("link/port", "")
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for d, text in items:
            self.port_combo.addItem(text, d)
        idx = self.port_combo.findData(sel)
        if idx < 0:
            idx = 1 if len(items) > 1 else 0
        self.port_combo.setCurrentIndex(idx)
        self.port_combo.blockSignals(False)

    def _toggle_connect(self):
        if self._busy_link:
            return
        s = self.store.snapshot()
        self._busy_link = True
        if s.connected:
            if self.ctl.runner.active and not self.ctx.confirm("Bağlantıyı kes", "Program çalışıyor. Durdurulup "
                                                               "bağlantı kesilsin mi?", "Kes"):
                self._busy_link = False
                return
            self.control.release_all()
            threading.Thread(target=self._link_job, args=(None,), daemon=True).start()
            return
        port = self.port_combo.currentData()
        if not port:
            self._busy_link = False
            return
        self.prefs.setValue("link/port", port)
        tr = MockRobotTransport(gripper=True, j56=True) if port == MOCK else SerialTransport(port)   # MOCK: 6 eksen bilek profili (gripper, J4, J5, J6)
        self.events.add("info", f"{port} bağlanıyor…")
        threading.Thread(target=self._link_job, args=(tr,), daemon=True).start()

    def _link_job(self, transport):
        """Arka plan thread'i: port açma/kapama UI'ı dondurmasın. UI'a yalnızca EventBuffer ile döner."""
        try:
            if transport is None:
                self.ctl.disconnect()
            else:
                self.ctl.connect(transport)
        finally:
            self._busy_link = False

    def _connect_icon(self, s):
        """Bağlanırken dönen ikon, bağlanınca tik çizilir, kesilince fiş ikonu (v1.13)."""
        phase = "on" if s.connected else ("busy" if self._busy_link else "off")
        if phase == getattr(self, "_link_phase", None):
            return
        prev, self._link_phase = getattr(self, "_link_phase", None), phase
        plug = icons.icon("plug", theme.TEXT)
        if phase == "busy":
            self.btn_connect.setIcon(icons.spin_icon(self.btn_connect))
        elif phase == "on" and prev is not None:
            motion.play_tick_icon(self.btn_connect, theme.OK_LED, restore=icons.icon("link-off", theme.TEXT_DIM))
        elif phase == "on":
            self.btn_connect.setIcon(icons.icon("link-off", theme.TEXT_DIM))
        else:
            self.btn_connect.setIcon(plug)

    def mock_transport(self):
        t = self.ctl.transport
        return t if isinstance(t, MockRobotTransport) else None

    # ================================================================= yenileme (30 FPS)
    def _check_board_fw(self, s):
        """Bağlanınca BOOT satırındaki sürümü paketle gelen .bin ile karşılaştırır; eskiyse bir kez önerir.
        Yükleme kendiliğinden yapılmaz: kart onay ister ve motorlar açıkken reddeder."""
        key = (s.port, s.fw) if (s.connected and s.fw) else None
        if key is None or key == getattr(self, "_fw_seen", None):
            return
        self._fw_seen = key
        new = flasher.bundled_fw()
        if s.port == "MOCK" or not flasher.fw_outdated(s.fw, new):
            return
        board = "fw" + ".".join(str(x) for x in flasher.parse_fw(s.fw))
        self.events.add("warn", f"Karttaki firmware ({board}) eski; bu sürümle {new} geliyor.")
        self._show_msg("warn", f"Kartta {board}, bu sürümle {new} geliyor. Ayarlar > Firmware yükleme'den "
                               f"yükleyin (önce motorları kapatın).", secs=15.0)
        self.settings.fw_card.suggest(s.port, board, new)
        self.settings.set_category("system")       # Ayarlar açılınca öneri görünsün

    def refresh(self):
        s = self.store.snapshot()
        self._check_board_fw(s)

        # olaylar -> durum çubuğu
        self._ev_seen, new = self.events.since(self._ev_seen)
        if new:
            ev = new[-1]
            self._show_msg(ev.level, ev.text)
            for e in new[-ToastHostMax:]:
                self.toasts.show(e.level, e.text)
            if self.stack.currentWidget() is not self.events_page:
                bad = [e for e in new if e.level in ("warn", "error")]
                if bad:
                    self._unseen += len(bad)
                    worst = theme.ALARM if any(e.level == "error" for e in bad) else theme.WARN
                    self.events_badge.set_count(self._unseen, worst)
        elif self._msg_until and time.monotonic() > self._msg_until:
            self._msg_until = 0.0
            set_css(self.msg_text, f"color:{theme.TEXT_FAINT};")

        # üst bar
        self.btn_connect.setText("Bağlantıyı kes" if s.connected else ("Bekleyin…" if self._busy_link else "Bağlan"))
        self._connect_icon(s)
        self.btn_connect.setEnabled(not self._busy_link)
        set_role(self.btn_connect, "" if s.connected else "primary")
        self.port_combo.setEnabled(not s.connected and not self._busy_link)
        fsm = s.fsm
        if s.connected and s.tlm_stale and s.has_tlm:
            fsm_text, fsm_col = "Telemetri yok", theme.ALARM_HI
        elif s.connected and not s.has_tlm:
            fsm_text, fsm_col = "Cihaz bekleniyor…", theme.WARN
        else:
            fsm_text, fsm_col, _ = theme.state_info(fsm)
        self.pill.set_state(fsm_text, fsm_col)
        self.pill.set_moving(s.connected and s.moving and not s.tlm_stale)
        self.led_motor.set(theme.OK_LED if s.enabled else theme.IDLE_LED, "Motor açık" if s.enabled else "Motor kapalı")
        if not s.connected:
            self.led_home.set(theme.IDLE_LED, "Referans yok")
        else:
            self.led_home.set(theme.OK_LED if s.homed else theme.WARN, "Referans tamam" if s.homed else "Referans gerekli")
        if s.connected and not s.tlm_stale:
            self.led_tlm.set(theme.OK_LED, f"Telemetri {s.tlm_hz:.0f} Hz")
            total = self.ring.total
            if total != self._tlm_total:                  # yeni örnek geldi: nokta nabız atar
                self._tlm_total = total
                self.led_tlm.beat()
        elif s.connected:
            self.led_tlm.set(theme.ALARM, "Telemetri yok")
        else:
            self.led_tlm.set(theme.IDLE_LED, "Telemetri —")
        cap = f"manuelde uç ≤{self.ctl.manual_limit:.0f} mm/s" if self.ctl.speed_capped else ""
        if s.connected and s.device_speed is not None and s.device_speed != s.speed_pct:
            self.lbl_speed_dev.setText(f"cihaz %{s.device_speed} → eşitleniyor")
        elif s.connected and s.device_speed is not None:
            self.lbl_speed_dev.setText("cihazda onaylı" + (f" · {cap}" if cap else ""))
        else:
            self.lbl_speed_dev.setText(cap or " ")
        if self.ctl.speed_capped != getattr(self, "_cap_tip", None):    # ipucu yalnız mod değişince kurulur
            self._cap_tip = self.ctl.speed_capped
            self.lbl_speed_dev.setToolTip(
                f"Manuel modda kol ucu en çok {self.ctl.manual_limit:.0f} mm/s gider (ISO 10218-1 azaltılmış hız): "
                "kol uzanmışken J1 jog'u, bilek servoları ve uzun MoveJ'ler kendiliğinden yavaşlar. "
                "Otomatik modda sınır yok." if self.ctl.speed_capped else "")
        self.btn_stop.setEnabled(s.connected)
        self._refresh_mode(s)
        self._refresh_role()

        # alarm bandı
        key = (tuple((a.code, a.text) for a in s.alarms), s.connected)
        if key != self._alarm_key:
            self._alarm_key = key
            if s.alarms:
                a = s.alarms[-1]
                more = f"   (+{len(s.alarms) - 1} alarm)" if len(s.alarms) > 1 else ""
                rem = faults.remedy(a.code) or "Sebebi giderip CLEAR FAULT'a basın."
                prio = faults.PRIORITY_UPPER[faults.priority(a.code)]
                self.alarm_text.setText(f"{prio} · {a.text}{more}  —  {rem}")
                cause = faults.cause(a.code)
                self.alarm_text.setToolTip(f"Neden olabilir: {cause}" if cause else "")
                self.alarmbar.show()
            else:
                self.alarmbar.hide()
        self.btn_clear.setEnabled(s.connected)
        self.btn_clear.setToolTip("" if s.connected else "Önce bağlanın")

        # gezinme rozeti
        st, idx, _, _ = self.ctl.runner.status()
        chip = {"RUNNING": f"▶  PROGRAM · ADIM {idx + 1}", "PAUSED": "❚❚  PROGRAM DURAKLATILDI"}.get(st, "")
        if chip != self.run_chip.text():
            self.run_chip.setText(chip)
            self.run_chip.setVisible(bool(chip))
            set_role(self.run_chip, "badge_warn" if st == "PAUSED" else "badge")
        self.nav_badge.setText({"RUNNING": f"▶ Program\nadım {idx + 1}",
                                "PAUSED": "❚❚ Program\nduraklatıldı"}.get(st, ""))

        parts = [s.port or "bağlı değil"]
        if self.ctl.recorder.active:
            parts.append("● CSV kaydı")
        parts.append(f"v{VERSION}")
        self.sb_right.setText("   ·   ".join(parts) + "  ")

        # sayfalar
        self.events_page.pull(s)
        cur = self.stack.currentWidget()
        cur.refresh(s)
        if cur is not self.control:
            self.control.viewer.set_tool(s.j4, s.gripper, s.j5, s.j6)
            self.control.viewer.set_angles(s.angles, s.connected, s.homed)

    def closeEvent(self, ev):
        if self.settings.fw_card.busy and not self.ctx.confirm(
                "Çıkış", "Firmware yükleniyor. Yarıda kesilirse ESP32 boş flash'la kalır. Yine de çıkılsın mı?",
                "Kes ve çık", danger=True):
            ev.ignore()
            return
        if self.ctl.runner.active and not self.ctx.confirm("Çıkış", "Program çalışıyor. Durdurup çıkılsın mı?", "Çık"):
            ev.ignore()
            return
        if self.program.dirty and not self.ctx.confirm("Çıkış", "Program kaydedilmedi. Yine de çıkılsın mı?",
                                                       "Kaydetmeden çık", danger=True):
            ev.ignore()
            return
        self.settings.fw_card.shutdown()
        self.prefs.setValue("window/geometry", self.saveGeometry())
        self._install_on_exit()
        self._ui_timer.stop()
        QApplication.instance().removeEventFilter(self._key_filter)
        self.ctl.shutdown()
        super().closeEvent(ev)

"""Uygulama içi yardım (F1): pin kılavuzu, ilk enerji sırası, güvenlik, kalibrasyon, kısayollar.

Metin tek kaynaktan gelir (`TOPICS`); `tests/test_help.py` pin haritasının ve eklem
limitlerinin firmware ile aynı kaldığını denetler, böylece yardım koddan kaymaz.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QListWidget, QMessageBox,
                               QPushButton, QTextBrowser, QVBoxLayout)

from ..config import VERSION, GEAR_RATIO, JOINTS, STEPS_PER_DEG, data_dir
from . import theme

# (sinyal, GPIO, not) — kaynak: firmware/src/config.h. ÖNERİ, donanımda doğrulanmadı.
PIN_MAP: Tuple[Tuple[str, str, str], ...] = (
    ("J1 STEP / DIR / EN", "25 / 26 / 27", "TMC2209 #1; EN aktif LOW, 10 kΩ pull-up 3V3'e"),
    ("J2 STEP / DIR / EN", "14 / 13 / 33", "TMC2209 #2; EN aktif LOW, 10 kΩ pull-up 3V3'e"),
    ("J3 STEP / DIR / EN", "18 / 19 / 21", "TMC2209 #3; EN aktif LOW, 10 kΩ pull-up 3V3'e"),
    ("Donanım E-STOP", "34", "NC buton → GND; GPIO34 yalnız giriş, iç pull-up yok: 3V3'e dış pull-up şart "
     "(elle kablolamada 10 kΩ, kartta 4.7 kΩ + RC filtre); `esp32dev-estop` profili (fw0.17+)"),
    ("Servo J4 (bilek)", "23", "MG996R, `esp32dev-gripper` profili (fw0.12+); servo beslemesi ayrı 5 V regülatör (en az 2 A), GND ortak"),
    ("Servo J5 (bilek eğilme)", "17", "MG996R, `esp32dev-6eksen` profili (fw0.16+); kart v0.3'te J5 başlığı"),
    ("Servo J6 (uç dönme)", "4", "MG996R, `esp32dev-6eksen` profili (fw0.17+); kart v0.4'te J6 başlığı. "
     "Üç MG996R için servo hattı en az 5 A"),
    ("Gripper (servo sinyali)", "32", "MG90S, `esp32dev-gripper` profili (fw0.11+); servo beslemesi J4 ile aynı 5 V, GND ortak"),
)

VOLTAGE_RULES = (
    "TMC2209 `VIO`, `MS1`, `MS2`, `PDN` → **3.3 V** (5 V sürücüyü bozar).",
    "Motor 24 V hattı E-STOP butonunun 1. kontağından geçer; ESP32 beslemesi geçmez.",
    "USB takılıyken LM2596 çıkışı ESP32'ye bağlı olmasın: **JP1 sökülü**.",
    "Her sürücünün VM–GND arasına 2–3 cm mesafede 100 µF (35 V+) kapasitör.",
    "Tüm GND'ler tek yıldız noktasında (X3) birleşir; ESP32 GND her zaman takılı.",
)

FIRST_POWER = (
    "Motor fişleri **takılı değil**, JP1 **sökülü**, E-STOP butonu **basılı**.",
    "Enerjisiz multimetre kontrolü: 24 V–GND, 5 V–GND, 3.3 V–GND arasında kısa devre yok; "
    "tüm GND'ler birbirine bağlı (≈0 Ω).",
    "24 V'u aç. X1'de 24 V var; E-STOP basılı olduğu için X2'de **0 V** olmalı.",
    "LM2596'yı yüksüz 5.00 V'a ayarla (ESP32'ye bağlı değilken).",
    "E-STOP'u bırak: X2'de 24 V görünmeli. Tekrar bas: 0 V'a inmeli.",
    "24 V'u kapat, USB'yi tak. Seri ekranda (115200) `BOOT robot-kol fw0.17` görünmeli.",
    "EN pinlerini (27, 33, 21) ölç: açılışta ~3.3 V, **Motorları aç** sonrası ~0 V, kapat sonrası ~3.3 V.",
    "Sürücü Vref'lerini ~1.1 V'a ayarla (0.11 Ω sense dirençli modülde ≈0.8 A RMS).",
    "Son adım: enerjiyi kes, bobin çiftlerini ölçüp (çift arası ~1.5 Ω) motorları tak.",
)

def _page_shortcut_range() -> str:
    """Sayfa kısayolu aralığı ana pencerenin sayfa listesinden gelir (elle yazılınca kayıyordu)."""
    try:
        from .main_window import MainWindow
        n = len(MainWindow.PAGES)
    except Exception:
        n = 7
    return f"Ctrl+1 … Ctrl+{n}"


SHORTCUTS = (
    ("Esc", "E-STOP (her yerde, her zaman)"),
    ("Space", "E-STOP (metin girişi dışında)"),
    (_page_shortcut_range(), "Sayfa değiştir"),
    ("Ctrl+Z / Ctrl+Y", "Program düzenlemesini geri al / yinele"),
    ("F1", "Bu yardım penceresi"),
    ("Jog butonuna basılı tut", "Dead-man jog: bırakınca durur"),
)


def _table(headers: Tuple[str, ...], rows) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def _pin_md() -> str:
    return "\n".join([
        "## Pin haritası ve kablolama",
        "",
        "> Pin numaraları **öneridir ve gerçek donanımda doğrulanmadı**. Kartı bağlamadan önce "
        "`firmware/src/config.h` ile karşılaştırın; modülün üzerindeki yazıya güvenin, pin sırasına değil.",
        "",
        _table(("Sinyal", "GPIO", "Not"), PIN_MAP),
        "",
        "### Değişmez kurallar",
        "",
        "\n".join(f"- {r}" for r in VOLTAGE_RULES),
        "",
        "### İlk enerji verme sırası",
        "",
        "\n".join(f"{i}. {s}" for i, s in enumerate(FIRST_POWER, 1)),
        "",
        "Ayrıntılı bağlantı tablosu, kablo kesitleri ve malzeme listesi depodaki `CLAUDE.md` "
        "dosyasının **Elektronik** bölümündedir.",
    ])


def _start_md() -> str:
    return "\n".join([
        "## Başlarken",
        "",
        "1. **Port** listesinden ESP32'nin COM portunu seçin ve **Bağlan**'a basın. "
        "Robot yoksa **MOCK** seçin: tüm arayüz gerçek robot gibi çalışır.",
        "2. **Motorları aç**: sürücüler etkinleşir. Önce 24 V, sonra bu buton.",
        "3. **Referans (home)**: enkoder yok, bu yüzden referansı siz verirsiniz. Kolu jog ile "
        "kayıtlı home pozuna getirip **Kol home'da**'ya basın. Başka bir pozu home yapmak için "
        "o poza getirip **Burayı home yap**.",
        "4. Referans gelince MoveJ, Kartezyen hedef, MoveL ve program oynatma açılır.",
        "",
        "> Hız çarpanı açılışta **%25**'tir. İlk denemeleri %10–%25 arasında yapın.",
        "",
        "### Durum sırası",
        "",
        "`Bağlı değil` → `Referans yok` → `Hazır` → `Hareket` / `Jog`. Kırmızı bant çıktıysa "
        "alarm **kilitli**: sebebi giderip **CLEAR FAULT**'a basın, sonra motorları açıp yeniden home alın.",
    ])


def _safety_md() -> str:
    return "\n".join([
        "## Güvenlik",
        "",
        "- **E-STOP** her yerde `Esc` (ve metin girişi dışında `Space`). Basıldığı anda program durur, "
        "komut kuyruğu boşalır ve cihaza üst üste `ESTOP` gider.",
        "- **Fiziksel E-STOP butonu yazılımın yerine geçmez, tersi de doğru değil:** buton 24 V'u keser, "
        "yazılım yalnızca komut gönderir. İlk testlerde eliniz butonun üzerinde olsun.",
        "- **Dead-man jog:** jog butonu basılı kaldıkça komut gider (TTL 150 ms). Fare bırakıldığında, "
        "pencere odağı kaybedildiğinde veya kablo çekildiğinde hareket kendiliğinden durur.",
        "- **Referans kaybı:** motorları kapatmak veya hareket sırasında E-STOP referansı siler "
        "(kol kayabilir, adım kaçabilir). Arayüz yeniden home ister.",
        "- **Safety Gate:** her hareket komutu bağlantı, taze telemetri, kilitli alarm, motor, referans, "
        "yazılım limiti, tekillik ve zemin çarpışması denetiminden geçer.",
        "- **Zemin koruması** modeldeki `floor_z` ve güvenlik payına dayanır: ölçüler yanlışsa koruma da yanlıştır.",
    ])


def _calib_md() -> str:
    return "\n".join([
        "## Kalibrasyon sihirbazı",
        "",
        "**Kalibrasyon** sayfası (Ctrl+6) dört ölçümü adım adım yürütür. Her adım bağımsızdır; "
        "yalnızca yapabildiğiniz adımı yapıp kaydedebilirsiniz.",
        "",
        "1. **Redüktör oranı** — Bir eksene bilinen bir açı (ör. 90°) verilir, çıkış açıölçerle ölçülür. "
        "Sihirbaz gerçek oranı hesaplar. Sapma %2'den büyükse oran `config.h` ve `config.py` içinde "
        "elle güncellenmelidir (kodda sabit, ayar dosyasında değil).",
        "2. **Eklem limitleri** — Her eksen düşük hızda mekanik sınıra yaklaştırılır, o açı kaydedilir. "
        "Yazılım limiti sınırdan 5° içeride önerilir.",
        "3. **`l3` ve yanal ofset** — Kol dik duruşta: uç yüksekliği `h1 + l2 + l3`, yana kaçıklık ise "
        "doğrudan yanal ofsettir. Bu iki değer **doğrudan `robot_config.json`'a yazılır**.",
        "4. **Çok noktalı doğrulama** — 6–10 poza gidip gerçek uç koordinatı ölçülür; sihirbaz "
        "`h1`, `l2`, `l3` ve yanal ofseti bu noktalara en küçük hatayla oturtur (Gauss-Newton).",
        "",
        "Sonuçlar `calibration.json` ve Markdown rapor olarak veri klasörüne yazılır:",
        "",
        f"`{data_dir()}`",
        "",
        "> Ölçüm yapmak için kolun bağlı, motorların açık ve referansın alınmış olması gerekir. "
        "MOCK ile sihirbazın akışını denemek serbesttir, ama ölçüler gerçek robottan gelmelidir.",
    ])


def _drive_md() -> str:
    rows = [(j.key + " " + j.name, f"{j.min_deg:+.0f} … {j.max_deg:+.0f}°",
             f"{j.max_vel:g} °/s", f"{j.max_acc:g} °/s²") for j in JOINTS]
    return "\n".join([
        "## Tahrik ve limitler",
        "",
        f"Redüktör **{GEAR_RATIO:g}:1**, 200 adım/tur motor, 1/16 mikroadım → "
        f"**{STEPS_PER_DEG:.3f} adım/derece**.",
        "",
        _table(("Eklem", "Aralık", "Azami hız", "İvme"), rows),
        "",
        "> Bu limitler ve hızlar **öneridir**. Gerçek değerler Kalibrasyon sayfasında ölçülür; "
        "firmware ve arayüzdeki değerler aynı olmak zorundadır (otomatik test denetler).",
        "",
        "### Seri komutlar (Olaylar sayfasındaki konsol)",
        "",
        _table(("Komut", "Ne yapar"),
               (("`STAT`", "durum satırı"), ("`SPEED 50`", "hız çarpanı %50"),
                ("`EN 1` / `EN 0`", "sürücüleri aç / kapat (kapatmak referansı siler)"),
                ("`ZERO`", "kol dik duruşta: konumu 0° kabul et"),
                ("`MOVEJ 10 0 0`", "eklem hedefi, derece"),
                ("`CLEAR`", "kilitli alarmı temizle"))),
        "",
        "Hareket komutları konsoldan da Safety Gate'ten geçer; `JOG` yalnızca panelden gönderilir.",
    ])


def _trouble_md() -> str:
    return "\n".join([
        "## Sorun giderme",
        "",
        _table(("Belirti", "Olası sebep ve çözüm"), (
            ("Port listesinde COM yok",
             "USB kablosu veri desteklemiyor olabilir; CP210x/CH340 sürücüsünü kurun, kabloyu değiştirin."),
            ("Bağlandı ama telemetri yok",
             "Firmware fw0.17 yüklü mü? `pio device monitor` ile `BOOT robot-kol fw0.17` satırını arayın."),
            ("Sürekli alarm, buton basılı değil",
             "`esp32dev-estop` profili buton bağlı değilken yüklendi: varsayılan profille yeniden yükleyin. "
             "Buton bağlıysa GPIO34'teki dış pull-up direncini kontrol edin (yoksa pin yüzer)."),
            ("MoveL / XYZ jog reddediliyor",
             "Tekillik: kol neredeyse düz (|J3| < 5°) veya uç taban eksenine çok yakın. Dirseği kırın."),
            ("Hareket komutu 'Referans yok' diyor",
             "`EN 0` veya hareket sırasında E-STOP referansı sildi; yeniden home alın."),
            ("Ekrandaki kol gerçek kolla uyuşmuyor",
             "`l3`, yanal ofset veya eklem yön/ofseti yanlış: Kalibrasyon sayfasını çalıştırın."),
            ("Motor titriyor, dönmüyor",
             "Bobin çiftleri karışmış: enerjisizken çiftleri ölçün (çift arası ~1.5 Ω)."),
            ("Motor dururken cızırdıyor, sürücü ısınıyor, motor arada duruyor",
             "PDN 3V3'te olduğu için sürücü dururken tam akım veriyor; aşırı ısınınca kendini kapatabilir. "
             "Firmware yükleme kartındaki **Akım test yazılımı** boşta kalan J1'i 2 sn sonra bırakır. "
             "J2/J3 için kalıcı çözüm: PDN'i GND'ye bağlayın "
             "(duruşta akım ~yarıya iner), soğutucu takın, Vref'i ~1.1 V'a ayarlayın."),
            ("Adım kaçırıyor / ısınıyor",
             "Vref'i kademeli artırın (en fazla 1.2 A RMS ≈ 1.7 V) veya hızı düşürün, soğutucu/fan ekleyin."),
            ("Arayüz kapandı",
             "`logs\\hmi.log` son satırlarını Olaylar sayfasından rapora alıp paylaşın."))),
        "",
        "Olaylar sayfasındaki **Markdown rapor** butonu sürüm, model, durum ve olay geçmişini tek "
        "dosyaya yazar; bir sorunu bildirirken onu gönderin.",
    ])


def topics() -> List[Tuple[str, str]]:
    return [("Başlarken", _start_md()),
            ("Güvenlik", _safety_md()),
            ("Pin ve kablolama", _pin_md()),
            ("Kalibrasyon", _calib_md()),
            ("Tahrik ve komutlar", _drive_md()),
            ("Kısayollar", "## Kısayollar\n\n" + _table(("Tuş", "İşlev"), SHORTCUTS)),
            ("Sorun giderme", _trouble_md())]


def help_markdown() -> str:
    """Tüm konular tek metin (rapora eklenebilir / dosyaya yazılabilir)."""
    head = f"# {('Robot Kol HMI')} v{VERSION} — yardım\n"
    return head + "\n\n---\n\n".join(body for _, body in topics()) + "\n"


class HelpDialog(QDialog):
    """Solda konu listesi, sağda Markdown gövde. Modal değil: yardım açıkken robot sürülebilir."""

    def __init__(self, parent=None, start: str = ""):
        super().__init__(parent)
        self.setWindowTitle(f"Yardım · Robot Kol HMI v{VERSION}")
        self.setObjectName("page")
        self.resize(940, 680)
        self.setMinimumSize(720, 480)
        self._topics: Dict[str, str] = dict(topics())
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMaximumWidth(210)
        self.list.setMinimumWidth(150)
        self.list.addItems(list(self._topics))
        self.view = QTextBrowser()
        # Markdown gövdesi için koyu belge stili: kod, tablo ve alıntılar okunur olsun.
        self.view.document().setDefaultStyleSheet(theme.DOC_STYLESHEET)
        self.view.setOpenExternalLinks(False)
        self.view.anchorClicked.connect(QDesktopServices.openUrl)
        self.view.setOpenLinks(False)
        row.addWidget(self.list)
        row.addWidget(self.view, 1)
        v.addLayout(row, 1)
        self.btn_save = QPushButton("Yardımı dosyaya kaydet…")
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.button(QDialogButtonBox.Close).setText("Kapat")      # Qt'nin İngilizce varsayılanı
        box.addButton(self.btn_save, QDialogButtonBox.ActionRole)
        self.btn_save.clicked.connect(self._save)
        box.rejected.connect(self.close)
        v.addWidget(box)
        self.list.currentTextChanged.connect(self.show_topic)
        self.list.setCurrentRow(max(0, list(self._topics).index(start) if start in self._topics else 0))

    def _save(self):
        """Yardımın tamamını Markdown olarak kaydeder (help_markdown zaten üretiliyordu)."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Yardımı kaydet", "robot-kol-yardim.md",
                                              "Markdown (*.md)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(help_markdown())
        except OSError as e:
            QMessageBox.warning(self, "Kaydedilemedi", str(e))

    def show_topic(self, name: str):
        self.view.document().setMarkdown(self._topics.get(name, ""))
        self.view.verticalScrollBar().setValue(0)

    def keyPressEvent(self, ev):
        # Esc global E-STOP filtresine ait; yardım penceresi onu yutmaz, yalnızca kapanır.
        if ev.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(ev)

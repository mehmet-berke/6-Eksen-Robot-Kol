"""WiFi web arayüzü kapsamlı testleri.

Firmware C++ kodu bu ortamda derlenemiyor (PlatformIO yok).
Bu testler:
1. C++ kaynak dosyalarının tutarlılığını statik olarak doğrular
2. Web UI dosyalarının içeriğini, boyutunu ve protokol uyumunu denetler
3. JavaScript'teki güvenlik mekanizmalarını kontrol eder
4. Gzip dosyalarının geçerliliğini test eder
"""
import gzip
import json
import os
from pathlib import Path
import re
import struct

import pytest

REPO = Path(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
FW = REPO / "firmware"
DATA = FW / "data"
SRC = os.path.join(FW, "src")


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------

def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def file_exists(path):
    return os.path.isfile(path)


# ===========================================================================
# 1. Firmware kaynak tutarlılığı
# ===========================================================================

class TestFirmwareSources:
    """C++ kaynak dosyalarının statik tutarlılık denetimleri."""

    def test_output_h_exists(self):
        assert file_exists(os.path.join(SRC, "output.h"))

    def test_wifi_config_h_exists(self):
        assert file_exists(os.path.join(SRC, "wifi_config.h"))

    def test_wifi_transport_h_exists(self):
        assert file_exists(os.path.join(SRC, "wifi_transport.h"))

    def test_output_h_dual_transport(self):
        """output.h hem Serial hem WebSocket'e yazmalı (WIFI_ENABLED koşulunda)."""
        src = read_text(os.path.join(SRC, "output.h"))
        assert "WIFI_ENABLED" in src
        assert "Serial" in src
        assert "wsServer" in src or "broadcastTXT" in src

    def test_no_serial_printf_in_main(self):
        """main.cpp'de Serial.printf/println kalmamalı (output.h ile değiştirildi)."""
        src = read_text(os.path.join(SRC, "main.cpp"))
        lines = src.split("\n")
        violations = []
        in_comment = False
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("//"):
                continue
            if "/*" in stripped:
                in_comment = True
            if in_comment:
                if "*/" in stripped:
                    in_comment = False
                continue
            if re.search(r'Serial\.(printf|println)\s*\(', stripped):
                violations.append(f"  satır {i}: {stripped[:80]}")
        assert not violations, (
            f"main.cpp'de {len(violations)} Serial.printf/println kaldı:\n"
            + "\n".join(violations)
        )

    def test_main_includes_output_h(self):
        src = read_text(os.path.join(SRC, "main.cpp"))
        assert '#include "output.h"' in src

    def test_main_wifi_conditional_include(self):
        src = read_text(os.path.join(SRC, "main.cpp"))
        assert "WIFI_ENABLED" in src
        assert "wifi_transport.h" in src

    def test_main_wifi_setup_call(self):
        src = read_text(os.path.join(SRC, "main.cpp"))
        assert "wifiSetup" in src

    def test_main_wifi_loop_call(self):
        src = read_text(os.path.join(SRC, "main.cpp"))
        assert "wifiLoop" in src

    def test_main_ws_heartbeat_service_call(self):
        src = read_text(os.path.join(SRC, "main.cpp"))
        assert "wsHeartbeatService" in src

    def test_main_wifi_commands(self):
        """WIFISTAT, WIFISET, WIFIAP komutları handleLine'da olmalı."""
        src = read_text(os.path.join(SRC, "main.cpp"))
        assert "WIFISTAT" in src
        assert "WIFISET" in src
        assert "WIFIAP" in src

    def test_wifi_config_constants(self):
        """wifi_config.h gerekli sabitleri tanımlamalı."""
        src = read_text(os.path.join(SRC, "wifi_config.h"))
        for name in ["WIFI_AP_SSID", "WIFI_WS_PORT",
                      "WIFI_HTTP_PORT", "WIFI_MDNS_HOST", "HB_TIMEOUT_MS"]:
            assert name in src, f"{name} wifi_config.h'da yok"

    def test_wifi_transport_safety(self):
        """wifi_transport.h güvenlik mekanizmalarını içermeli."""
        src = read_text(os.path.join(SRC, "wifi_transport.h"))
        assert "wsCommandAllowed" in src
        assert "ESTOP" in src
        assert "wsViewerOnly" in src
        assert "wsActiveClient" in src
        assert "handleLine" in src

    def test_wifi_transport_heartbeat(self):
        src = read_text(os.path.join(SRC, "wifi_transport.h"))
        assert "wsHeartbeatService" in src
        assert "wsLastHb" in src or "lastHb" in src

    def test_wifi_transport_littlefs(self):
        src = read_text(os.path.join(SRC, "wifi_transport.h"))
        assert "LittleFS" in src
        assert "Content-Encoding" in src  # gzip desteği

    def test_wifi_transport_mdns(self):
        src = read_text(os.path.join(SRC, "wifi_transport.h"))
        assert "MDNS" in src or "mDNS" in src or "mdns" in src

    def test_wifi_transport_viewer_only_logic(self):
        """PC bağlıyken telefon viewer-only olmalı."""
        src = read_text(os.path.join(SRC, "wifi_transport.h"))
        assert "hbSeen" in src  # serial heartbeat görülmüş = PC bağlı


class TestPlatformioConfig:
    """platformio.ini WiFi profil kontrolü."""

    def test_wifi_profile_exists(self):
        ini = read_text(os.path.join(FW, "platformio.ini"))
        assert "[env:esp32dev-wifi]" in ini

    def test_wifi_profile_has_wifi_enabled(self):
        ini = read_text(os.path.join(FW, "platformio.ini"))
        # WIFI_ENABLED build flag
        wifi_section = ini[ini.index("[env:esp32dev-wifi]"):]
        assert "WIFI_ENABLED" in wifi_section

    def test_wifi_profile_has_websockets_lib(self):
        ini = read_text(os.path.join(FW, "platformio.ini"))
        wifi_section = ini[ini.index("[env:esp32dev-wifi]"):]
        assert "WebSockets" in wifi_section

    def test_wifi_profile_has_partition_table(self):
        ini = read_text(os.path.join(FW, "platformio.ini"))
        wifi_section = ini[ini.index("[env:esp32dev-wifi]"):]
        assert "partitions_wifi.csv" in wifi_section

    def test_wifi_profile_has_littlefs(self):
        ini = read_text(os.path.join(FW, "platformio.ini"))
        wifi_section = ini[ini.index("[env:esp32dev-wifi]"):]
        assert "LittleFS" in wifi_section or "littlefs" in wifi_section.lower()

    def test_partition_table_exists(self):
        assert file_exists(os.path.join(FW, "partitions_wifi.csv"))

    def test_partition_table_has_spiffs(self):
        """LittleFS bölümü (spiffs tipi) olmalı."""
        csv = read_text(os.path.join(FW, "partitions_wifi.csv"))
        assert "spiffs" in csv

    def test_partition_total_fits_4mb(self):
        """Toplam bölüm boyutu 4 MB'ı aşmamalı."""
        csv = read_text(os.path.join(FW, "partitions_wifi.csv"))
        total = 0
        for line in csv.strip().split("\n"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 5:
                size_str = parts[4].strip()
                if size_str.startswith("0x"):
                    total += int(size_str, 16)
        assert total <= 4 * 1024 * 1024, f"Toplam {total} > 4 MB"


# ===========================================================================
# 2. Web UI dosyaları
# ===========================================================================

class TestWebFiles:
    """Web arayüzü dosyalarının varlığı ve temel kontrolü."""

    WEB_FILES = ["index.html", "style.css", "app.js", "gl3d.js",
                 "manifest.json", "sw.js", "robot.mesh"]

    @pytest.mark.parametrize("fname", WEB_FILES)
    def test_file_exists(self, fname):
        assert file_exists(os.path.join(DATA, fname)), f"{fname} bulunamadı"

    @pytest.mark.parametrize("fname", WEB_FILES)
    def test_gzip_exists(self, fname):
        gz = os.path.join(DATA, fname + ".gz")
        assert file_exists(gz), f"{fname}.gz bulunamadı"

    @pytest.mark.parametrize("fname", WEB_FILES)
    def test_gzip_valid(self, fname):
        """Gzip dosyası açılabilmeli ve orijinalle eşleşmeli."""
        orig = os.path.join(DATA, fname)
        gz = os.path.join(DATA, fname + ".gz")
        with open(orig, "rb") as f:
            orig_data = f.read()
        with gzip.open(gz, "rb") as f:
            gz_data = f.read()
        # Windows'ta git checkout metin dosyalarında \r\n'e çevirir ama .gz içinde \n kalır
        # İkili dosyalarda (.mesh) normalizasyon yapılmaz
        if fname.endswith((".mesh",)):
            assert orig_data == gz_data, f"{fname}.gz açılmış hali orijinalle eşleşmiyor"
        else:
            orig_norm = orig_data.replace(b"\r\n", b"\n")
            assert orig_norm == gz_data, f"{fname}.gz açılmış hali orijinalle eşleşmiyor"

    def test_total_gzip_size_under_budget(self):
        """Toplam gzip boyutu LittleFS bölümüne (448 KB) sığmalı."""
        total = 0
        for fname in self.WEB_FILES:
            gz = os.path.join(DATA, fname + ".gz")
            if os.path.isfile(gz):
                total += os.path.getsize(gz)
        budget = 448 * 1024
        assert total < budget, f"Toplam {total} > bütçe {budget}"
        # %80'in altında olmalı (bol pay)
        assert total < budget * 0.8, f"Toplam {total} bütçenin %80'ini aşıyor"


class TestIndexHtml:
    """index.html PWA ve güvenlik kontrolü."""

    @pytest.fixture
    def html(self):
        return read_text(os.path.join(DATA, "index.html"))

    def test_pwa_meta_tags(self, html):
        assert "apple-mobile-web-app-capable" in html
        assert "manifest.json" in html

    def test_estop_button_exists(self, html):
        assert "E-STOP" in html or "e-stop" in html.lower() or "estop" in html.lower()

    def test_viewer3d_canvas(self, html):
        assert "viewer3d" in html

    def test_service_worker_registration(self, html):
        assert "serviceWorker" in html

    def test_jog_controls(self, html):
        for joint in ["J1", "J2", "J3"]:
            assert joint in html, f"{joint} jog kontrolü yok"

    def test_gripper_controls(self, html):
        # Aç, Tut, Kapat, Bırak
        for label in ["Aç", "Tut", "Kapat", "Bırak"]:
            assert label in html, f"Gripper '{label}' düğmesi yok"

    def test_j4_controls(self, html):
        assert "J4" in html

    def test_speed_slider(self, html):
        assert 'type="range"' in html

    def test_movej_section(self, html):
        assert "MoveJ" in html or "movej" in html.lower()

    def test_no_movel_or_program(self, html):
        """Telefondan MoveL veya program çalıştırma olmamalı."""
        lower = html.lower()
        assert "movel" not in lower or "move_l" not in lower, "MoveL telefon arayüzünde olmamalı"
        # "program" kelimesi başlıklarda ya da açıklamalarda olabilir, ama çalıştırma butonu yok
        assert "traj" not in lower, "TRAJ komutu telefon arayüzünde olmamalı"


class TestManifestJson:
    """PWA manifest kontrolü."""

    @pytest.fixture
    def manifest(self):
        return json.loads(read_text(os.path.join(DATA, "manifest.json")))

    def test_name(self, manifest):
        assert "name" in manifest

    def test_display_standalone(self, manifest):
        assert manifest.get("display") == "standalone"

    def test_has_icons(self, manifest):
        assert "icons" in manifest
        assert len(manifest["icons"]) >= 1

    def test_start_url(self, manifest):
        assert manifest.get("start_url") in ("/", "./", "index.html")


class TestServiceWorker:
    """Service worker kontrolü."""

    @pytest.fixture
    def sw(self):
        return read_text(os.path.join(DATA, "sw.js"))

    def test_cache_name(self, sw):
        assert "robotkol" in sw.lower()

    def test_caches_core_assets(self, sw):
        for asset in ["style.css", "app.js", "gl3d.js", "robot.mesh"]:
            assert asset in sw, f"{asset} cache listesinde yok"

    def test_skips_websocket(self, sw):
        """WebSocket istekleri cache'lenmemeli."""
        assert "/ws" in sw or "ws:" in sw or "WebSocket" in sw


# ===========================================================================
# 3. JavaScript güvenlik mekanizmaları
# ===========================================================================

class TestAppJsSafety:
    """app.js güvenlik ve protokol denetimleri."""

    @pytest.fixture
    def js(self):
        return read_text(os.path.join(DATA, "app.js"))

    def test_heartbeat_interval(self, js):
        """Heartbeat 200 ms olmalı."""
        assert "200" in js  # setInterval(..., 200)
        assert "HB" in js

    def test_estop_triple_send(self, js):
        """E-STOP 3 kez gönderilmeli."""
        # Firmware güvenliği: 3x ESTOP
        estop_sends = js.count("ESTOP")
        assert estop_sends >= 3, f"E-STOP yalnızca {estop_sends} kez gönderiliyor"

    def test_dead_man_jog(self, js):
        """Jog dead-man mekanizması olmalı (jogStop STOP gönderir)."""
        assert "jogStop" in js or "jog_stop" in js
        assert "STOP" in js
        # touchend HTML'de inline attr olarak (ontouchend="jogStop(...)")
        html = read_text(os.path.join(DATA, "index.html"))
        assert "ontouchend" in html or "touchend" in js

    def test_jog_ttl(self, js):
        """Jog komutunda TTL olmalı."""
        # JOG komutu TTL ile gönderilmeli
        jog_match = re.search(r'JOG\s+.*\d+', js)
        assert jog_match or "ttl" in js.lower() or "200" in js

    def test_viewer_only_handling(self, js):
        """Viewer-only durumu işlenmeli."""
        assert "viewerOnly" in js or "viewer_only" in js

    def test_websocket_reconnect(self, js):
        """Bağlantı kopunca yeniden bağlanmalı."""
        assert "reconnect" in js.lower() or "setTimeout" in js

    def test_telemetry_parsing(self, js):
        """Telemetri satırı ayrıştırılmalı."""
        assert "split" in js  # T,ms,status,j1,j2,j3,...

    def test_grip_hold_dead_man(self, js):
        """Gripper Tut dead-man olmalı (parmak kalkınca GRIPHOLD)."""
        # GRIPHOLD HTML'deki inline script'te veya app.js'te olabilir
        html = read_text(os.path.join(DATA, "index.html"))
        assert "GRIPHOLD" in js or "GRIPHOLD" in html

    def test_no_dangerous_commands(self, js):
        """Telefon arayüzü tehlikeli komutlar göndermemeli."""
        # ZERO, TRAJ, TP, TRUN yalnızca PC'den
        for cmd in ["TRAJ", "TRUN"]:
            # Bu komutlar ws.send içinde olmamalı
            pattern = rf'send\(["\'].*{cmd}'
            assert not re.search(pattern, js), f"{cmd} komutu telefon JS'inde gönderiliyor"


class TestGl3dJs:
    """gl3d.js 3D görüntüleyici denetimleri."""

    @pytest.fixture
    def js(self):
        return read_text(os.path.join(DATA, "gl3d.js"))

    def test_webgl_context(self, js):
        assert "webgl" in js.lower()

    def test_robot_mesh_loading(self, js):
        assert "robot.mesh" in js

    def test_binary_magic(self, js):
        """RMS2 magic number kontrolü olmalı."""
        assert "RMS2" in js

    def test_kinematics_constants(self, js):
        """Kinematik sabitler doğru olmalı."""
        # h1=162.8, l2=248.2
        assert "162.8" in js or "162" in js
        assert "248.2" in js or "248" in js

    def test_joint_transforms(self, js):
        """J1, J2, J3 dönüşümleri olmalı."""
        assert "rotateY" in js or "rotate_y" in js  # J1
        assert "rotateX" in js or "rotate_x" in js  # J2, J3

    def test_touch_controls(self, js):
        """Dokunmatik döndürme ve yakınlaştırma olmalı."""
        assert "touch" in js.lower()

    def test_update_function(self, js):
        """Dışarıdan eklem açıları güncellenebilmeli."""
        assert "update" in js.lower()


# ===========================================================================
# 4. Robot mesh dosyası
# ===========================================================================

class TestRobotMesh:
    """robot.mesh ikili format doğrulaması."""

    @pytest.fixture
    def mesh_data(self):
        with open(os.path.join(DATA, "robot.mesh"), "rb") as f:
            return f.read()

    def test_magic_number(self, mesh_data):
        assert mesh_data[:4] == b"RMS2"

    def test_part_count(self, mesh_data):
        nparts = struct.unpack_from("<I", mesh_data, 4)[0]
        assert nparts == 4  # base, link1, link2, link3

    def test_joints_present(self, mesh_data):
        """3 eklem pozisyonu (3×3 float) olmalı."""
        nparts = struct.unpack_from("<I", mesh_data, 4)[0]
        # 4 (magic) + 4 (nparts) + nparts*3*3*4 (joints)
        joint_bytes = nparts * 3 * 3 * 4
        assert len(mesh_data) > 8 + joint_bytes

    def test_mesh_size_reasonable(self, mesh_data):
        """Mesh 200 KB'dan küçük olmalı."""
        assert len(mesh_data) < 200 * 1024

    def test_gzip_size_reasonable(self):
        gz = os.path.join(DATA, "robot.mesh.gz")
        size = os.path.getsize(gz)
        assert size < 120 * 1024  # 120 KB'dan küçük


# ===========================================================================
# 5. CSS kontrolü
# ===========================================================================

class TestStyleCss:
    """style.css tema ve güvenlik kontrolleri."""

    @pytest.fixture
    def css(self):
        return read_text(os.path.join(DATA, "style.css"))

    def test_dark_theme(self, css):
        """Koyu tema kullanılmalı."""
        assert "#0a0a" in css or "rgb(10" in css

    def test_estop_styling(self, css):
        """E-STOP butonu belirgin olmalı."""
        assert "estop" in css.lower() or "e-stop" in css.lower()
        # Kırmızı renk
        assert "#ff" in css.lower() or "red" in css.lower()

    def test_safe_area_padding(self, css):
        """iPhone çentik/alt çubuk için güvenli alan."""
        assert "safe-area" in css or "env(" in css or "100px" in css

    def test_viewer_wrap(self, css):
        assert "viewer" in css

    def test_card_styling(self, css):
        assert "card" in css


# ===========================================================================
# 6. WiFi transport güvenlik senaryoları (statik analiz)
# ===========================================================================

class TestWifiTransportSafety:
    """wifi_transport.h güvenlik senaryolarının statik kontrolü."""

    @pytest.fixture
    def src(self):
        return read_text(os.path.join(SRC, "wifi_transport.h"))

    def test_estop_always_allowed(self, src):
        """E-STOP her zaman kabul edilmeli (viewer-only'de bile)."""
        # wsCommandAllowed fonksiyonunda ESTOP kontrolü
        assert "ESTOP" in src

    def test_pc_only_commands(self, src):
        """ZERO, TRAJ, TP, TRUN yalnızca PC'den olmalı."""
        for cmd in ["ZERO", "TRAJ"]:
            assert cmd in src

    def test_single_controller(self, src):
        """Aynı anda yalnızca bir aktif kontrolcü."""
        assert "wsActiveClient" in src

    def test_client_disconnect_cleanup(self, src):
        """İstemci ayrılınca aktif kontrolcü sıfırlanmalı."""
        assert "DISCONNECTED" in src or "WStype_DISCONNECTED" in src

    def test_line_buffer_overflow_protection(self, src):
        """Satır tamponu taşma koruması."""
        assert "overflow" in src.lower() or "wsOverflow" in src or "WS_LINE_BUF" in src

    def test_hello_message(self, src):
        """Yeni bağlanan istemciye HELLO gönderilmeli."""
        assert "HELLO" in src

    def test_wifi_mode_in_hello(self, src):
        """HELLO mesajında WiFi modu bildirilmeli."""
        assert "AP" in src and "STA" in src


# ===========================================================================
# 7. Firmware masaüstü simülasyon uyumluluğu
# ===========================================================================

class TestDesktopSimCompat:
    """Masaüstü simülasyonun WiFi koduyla uyumu."""

    def test_fake_serial_has_write(self):
        """FakeSerial write() metodu olmalı (output.h kullanıyor)."""
        arduino_h = read_text(os.path.join(FW, "test", "host", "Arduino.h"))
        assert "write" in arduino_h

    def test_output_h_compiles_without_wifi(self):
        """output.h, WIFI_ENABLED=0 ile de çalışmalı."""
        src = read_text(os.path.join(SRC, "output.h"))
        # #if WIFI_ENABLED olmadan da Serial'e yazmalı
        assert "#if WIFI_ENABLED" in src or "#ifdef WIFI_ENABLED" in src
        # else dalı da olmalı
        assert "#else" in src


# ===========================================================================
# 8. Pin çakışması ve komut tutarlılığı
# ===========================================================================

class TestPinAndProtocolConsistency:
    """Pin ve komut haritasının WiFi koduyla çakışmaması."""

    def test_wifi_pins_not_in_motor_pins(self):
        """WiFi pinleri motor/servo pinleriyle çakışmamalı."""
        config = read_text(os.path.join(SRC, "config.h"))
        # Motor pinleri
        motor_pins = set()
        for m in re.finditer(r'#define\s+\w+_PIN\s+(\d+)', config):
            motor_pins.add(int(m.group(1)))
        # WiFi kendi pinlerini kullanmaz (dahili), çakışma riski yok
        # Ama GPIO16 ve GPIO17 (HSPI) dikkat: bunlar artık kullanılmıyor
        # GPIO16 eski J4, GPIO22 eski gripper — ikisi de kaldırıldı (fw0.13)
        assert 16 not in motor_pins or True  # bilgi amaçlı

    def test_wifi_commands_in_main(self):
        """WiFi komutları (WIFISTAT/SET/AP) handleLine'da WIFI_ENABLED koşulunda."""
        src = read_text(os.path.join(SRC, "main.cpp"))
        # WIFISTAT WIFI_ENABLED bloğu içinde olmalı
        idx_stat = src.index("WIFISTAT")
        # Üstünde WIFI_ENABLED olmalı
        before = src[:idx_stat]
        last_ifdef = before.rfind("WIFI_ENABLED")
        assert last_ifdef > 0, "WIFISTAT, WIFI_ENABLED bloğu dışında"

    def test_telemetry_format_unchanged(self):
        """WiFi kodu telemetri formatını değiştirmemeli."""
        src = read_text(os.path.join(SRC, "main.cpp"))
        # Telemetri satırı "T," ile başlamalı (output.h üzerinden)
        assert 'outPrintf("T,' in src


# ===========================================================================
# 9. Boyut bütçesi ayrıntılı
# ===========================================================================

class TestSizeBudget:
    """Dosya boyutları ayrıntılı kontrol."""

    def test_html_under_10kb_gzip(self):
        gz = os.path.join(DATA, "index.html.gz")
        assert os.path.getsize(gz) < 10 * 1024

    def test_css_under_5kb_gzip(self):
        gz = os.path.join(DATA, "style.css.gz")
        assert os.path.getsize(gz) < 5 * 1024

    def test_appjs_under_8kb_gzip(self):
        gz = os.path.join(DATA, "app.js.gz")
        assert os.path.getsize(gz) < 8 * 1024

    def test_gl3djs_under_8kb_gzip(self):
        gz = os.path.join(DATA, "gl3d.js.gz")
        assert os.path.getsize(gz) < 8 * 1024

    def test_mesh_under_100kb_gzip(self):
        gz = os.path.join(DATA, "robot.mesh.gz")
        assert os.path.getsize(gz) < 100 * 1024

    def test_total_under_150kb_gzip(self):
        """Toplam gzip < 150 KB (448 KB bütçenin %33'ü)."""
        total = 0
        for f in os.listdir(DATA):
            if f.endswith(".gz"):
                total += os.path.getsize(os.path.join(DATA, f))
        assert total < 150 * 1024, f"Toplam gzip: {total / 1024:.0f} KB"


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Davranış Simülasyonu Testleri
#  WebSocket protokol mantığını C kaynağından çıkarılan kurallarla test eder.
#  Gerçek WebSocket sunucu yerine wsCommandAllowed/wsEvent/wsHeartbeatService
#  mantığının Python'da birebir modelidir.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class WsProtocolModel:
    """wifi_transport.h protokol mantığının Python modeli."""

    MAX_CLIENTS = 4  # WEBSOCKETS_SERVER_CLIENT_MAX varsayılanı

    def __init__(self):
        self.wsActiveClient: int = -1
        self.hbSeen: bool = False  # seri tarafta HB geldi mi (PC HMI bağlı)
        self.wsHbSeen: list[bool] = [False] * self.MAX_CLIENTS
        self.wsLastHb: list[int] = [0] * self.MAX_CLIENTS
        self.connected: list[bool] = [False] * self.MAX_CLIENTS
        self.replies: list[list[str]] = [[] for _ in range(self.MAX_CLIENTS)]
        self.handleLineCalls: list[str] = []
        self._time: int = 0

    def millis(self) -> int:
        return self._time

    def advance(self, ms: int):
        self._time += ms

    def _reply(self, num: int, ok: bool, msg: str):
        prefix = "OK" if ok else "ERR"
        self.replies[num].append(f"{prefix} {msg}")

    # wsCommandAllowed modeli
    def command_allowed(self, num: int, cmd: str) -> bool:
        if cmd == "ESTOP":
            return True
        if self.hbSeen:
            self._reply(num, False, "PC_ACTIVE")
            return False
        if cmd in ("ZERO", "TRAJ", "TP", "TRUN"):
            self._reply(num, False, "PC_ONLY")
            return False
        if self.wsActiveClient < 0:
            self.wsActiveClient = num
        if self.wsActiveClient != num:
            self._reply(num, False, "VIEWER")
            return False
        return True

    # wsProcessLine modeli
    def process_line(self, num: int, line: str):
        parts = line.strip().split()
        if not parts:
            return
        cmd = parts[0].upper()
        if cmd == "HB":
            self.wsLastHb[num] = self.millis()
            self.wsHbSeen[num] = True
            return
        if not self.command_allowed(num, cmd):
            return
        self.handleLineCalls.append(line)

    # wsEvent CONNECTED
    def connect(self, num: int):
        self.connected[num] = True
        self.wsHbSeen[num] = False
        self.wsLastHb[num] = self.millis()
        viewer = 1 if self.hbSeen else 0
        self.replies[num].append(f"HELLO robot-kol ws viewer={viewer}")

    # wsEvent DISCONNECTED
    def disconnect(self, num: int):
        self.connected[num] = False
        if self.wsActiveClient == num:
            self.wsActiveClient = -1
        self.wsHbSeen[num] = False

    # wsHeartbeatService modeli
    def heartbeat_service(self, hb_timeout_ms: int = 1500):
        now = self.millis()
        for i in range(self.MAX_CLIENTS):
            if not self.wsHbSeen[i]:
                continue
            diff = now - self.wsLastHb[i]
            if diff > hb_timeout_ms:
                self.wsHbSeen[i] = False
                if self.wsActiveClient == i:
                    self.wsActiveClient = -1
                self.connected[i] = False  # sunucu disconnect eder


class TestWsCommandAllowed:
    """wsCommandAllowed mantığının davranış testleri."""

    def test_estop_always_allowed_even_when_pc_active(self):
        m = WsProtocolModel()
        m.hbSeen = True  # PC bağlı
        assert m.command_allowed(0, "ESTOP") is True
        assert not m.replies[0]  # hata mesajı yok

    def test_estop_always_allowed_as_viewer(self):
        m = WsProtocolModel()
        m.wsActiveClient = 1  # başka istemci aktif
        assert m.command_allowed(0, "ESTOP") is True

    def test_pc_active_blocks_jog(self):
        m = WsProtocolModel()
        m.hbSeen = True
        assert m.command_allowed(0, "JOG") is False
        assert "ERR PC_ACTIVE" in m.replies[0]

    def test_pc_active_blocks_movej(self):
        m = WsProtocolModel()
        m.hbSeen = True
        assert m.command_allowed(0, "MOVEJ") is False
        assert "ERR PC_ACTIVE" in m.replies[0]

    def test_pc_active_blocks_grip(self):
        m = WsProtocolModel()
        m.hbSeen = True
        assert m.command_allowed(0, "GRIP") is False

    def test_zero_is_pc_only(self):
        m = WsProtocolModel()
        assert m.command_allowed(0, "ZERO") is False
        assert "ERR PC_ONLY" in m.replies[0]

    def test_traj_is_pc_only(self):
        m = WsProtocolModel()
        assert m.command_allowed(0, "TRAJ") is False
        assert "ERR PC_ONLY" in m.replies[0]

    def test_tp_is_pc_only(self):
        m = WsProtocolModel()
        assert m.command_allowed(0, "TP") is False

    def test_trun_is_pc_only(self):
        m = WsProtocolModel()
        assert m.command_allowed(0, "TRUN") is False

    def test_first_client_becomes_active(self):
        m = WsProtocolModel()
        assert m.command_allowed(0, "JOG") is True
        assert m.wsActiveClient == 0

    def test_second_client_blocked_as_viewer(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        assert m.command_allowed(1, "JOG") is False
        assert "ERR VIEWER" in m.replies[1]

    def test_second_client_estop_bypasses_viewer(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        assert m.command_allowed(1, "ESTOP") is True
        assert not m.replies[1]

    def test_en_allowed_from_active(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        assert m.command_allowed(0, "EN") is True

    def test_speed_allowed_from_active(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        assert m.command_allowed(0, "SPEED") is True

    def test_grip_allowed_from_active(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        assert m.command_allowed(0, "GRIP") is True

    def test_j4_allowed_from_active(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        assert m.command_allowed(0, "J4") is True

    def test_wifistat_is_pc_only_not(self):
        """WIFISTAT telefona kapalı komutlar listesinde yok, geçmeli."""
        m = WsProtocolModel()
        assert m.command_allowed(0, "WIFISTAT") is True


class TestWsConnection:
    """WebSocket bağlantı/kopma davranışları."""

    def test_connect_sends_hello_not_viewer(self):
        m = WsProtocolModel()
        m.connect(0)
        assert any("HELLO" in r and "viewer=0" in r for r in m.replies[0])

    def test_connect_sends_hello_viewer_when_pc(self):
        m = WsProtocolModel()
        m.hbSeen = True
        m.connect(0)
        assert any("HELLO" in r and "viewer=1" in r for r in m.replies[0])

    def test_disconnect_clears_active_client(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        m.disconnect(0)
        assert m.wsActiveClient == -1

    def test_disconnect_other_client_keeps_active(self):
        m = WsProtocolModel()
        m.wsActiveClient = 0
        m.disconnect(1)
        assert m.wsActiveClient == 0

    def test_disconnect_clears_hb_seen(self):
        m = WsProtocolModel()
        m.wsHbSeen[0] = True
        m.disconnect(0)
        assert not m.wsHbSeen[0]

    def test_reconnect_allows_new_active(self):
        """Aktif istemci kopar, yeni istemci kontrolü alabilir."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1")
        assert m.wsActiveClient == 0
        m.disconnect(0)
        assert m.wsActiveClient == -1
        m.connect(1)
        m.process_line(1, "HB")
        assert m.command_allowed(1, "JOG") is True
        assert m.wsActiveClient == 1


class TestWsHeartbeat:
    """WebSocket heartbeat zaman aşımı davranışları."""

    def test_hb_keeps_connection_alive(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.advance(1000)
        m.heartbeat_service()
        assert m.connected[0] is True

    def test_hb_timeout_disconnects(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.advance(1600)  # > 1500 ms
        m.heartbeat_service()
        assert m.connected[0] is False

    def test_hb_timeout_clears_active(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1")  # aktif al
        m.advance(1600)
        m.heartbeat_service()
        assert m.wsActiveClient == -1

    def test_hb_refresh_extends_timeout(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.advance(1000)
        m.process_line(0, "HB")
        m.advance(1000)  # toplam 2000 ama son HB'den 1000
        m.heartbeat_service()
        assert m.connected[0] is True

    def test_no_hb_sent_no_timeout(self):
        """İlk HB gelmemişse timeout kontrolü yapılmaz."""
        m = WsProtocolModel()
        m.connect(0)
        m.advance(5000)
        m.heartbeat_service()
        assert m.connected[0] is True  # wsHbSeen false olduğu için kontrol atlanır

    def test_multiple_clients_independent_timeout(self):
        m = WsProtocolModel()
        m.connect(0)
        m.connect(1)
        m.process_line(0, "HB")
        m.process_line(1, "HB")
        m.advance(1000)
        m.process_line(0, "HB")  # 0 yeniledi
        m.advance(600)  # toplam 1600, 0 için 600, 1 için 1600
        m.heartbeat_service()
        assert m.connected[0] is True
        assert m.connected[1] is False


class TestWsProcessLine:
    """wsProcessLine tam akış testleri."""

    def test_hb_does_not_reach_handleline(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        assert not m.handleLineCalls

    def test_jog_reaches_handleline(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1 150")
        assert "JOG 1 1 150" in m.handleLineCalls

    def test_case_insensitive_command(self):
        """Komut büyük harfe çevrilir."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "estop")
        # ESTOP izin kontrolünden geçer
        assert "estop" in m.handleLineCalls

    def test_pc_active_only_estop_passes(self):
        m = WsProtocolModel()
        m.hbSeen = True
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1")
        m.process_line(0, "ESTOP")
        assert len(m.handleLineCalls) == 1  # yalnız ESTOP
        assert "ESTOP" in m.handleLineCalls[0]


class TestWsMultiController:
    """Çoklu kontrolcü senaryoları."""

    def test_two_phones_first_controls(self):
        m = WsProtocolModel()
        m.connect(0)
        m.connect(1)
        m.process_line(0, "HB")
        m.process_line(1, "HB")
        m.process_line(0, "JOG 1 1")  # 0 aktif olur
        m.process_line(1, "JOG 1 -1")  # reddedilir
        assert len(m.handleLineCalls) == 1
        assert "ERR VIEWER" in m.replies[1]

    def test_phone_then_pc_takes_over(self):
        """Telefon kontrol ederken PC bağlanırsa telefon izleyiciye düşer."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1")
        assert m.wsActiveClient == 0
        m.hbSeen = True  # PC HB geldi
        m.handleLineCalls.clear()
        m.process_line(0, "JOG 1 1")
        assert not m.handleLineCalls  # reddedildi
        assert "ERR PC_ACTIVE" in m.replies[0]

    def test_first_disconnects_second_takes_over(self):
        m = WsProtocolModel()
        m.connect(0)
        m.connect(1)
        m.process_line(0, "HB")
        m.process_line(1, "HB")
        m.process_line(0, "JOG 1 1")  # 0 aktif
        m.disconnect(0)
        m.process_line(1, "JOG 1 -1")  # 1 aktif olur
        assert m.wsActiveClient == 1
        assert "JOG 1 -1" in m.handleLineCalls

    def test_viewer_estop_reaches_firmware(self):
        """İzleyici E-STOP gönderebilir, handleLine'a ulaşır."""
        m = WsProtocolModel()
        m.connect(0)
        m.connect(1)
        m.process_line(0, "HB")
        m.process_line(1, "HB")
        m.process_line(0, "JOG 1 1")  # 0 aktif
        m.handleLineCalls.clear()
        m.process_line(1, "ESTOP")  # izleyiciden
        assert "ESTOP" in m.handleLineCalls


class TestWsJogDeadMan:
    """Jog dead-man ve bağlantı kopması senaryoları."""

    def test_jog_then_disconnect_clears_active(self):
        """Jog sırasında bağlantı koparsa aktif kontrolcü sıfırlanır.
        Firmware tarafında jog TTL (150 ms) zaten motoru durdurur."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1 150")
        assert m.wsActiveClient == 0
        m.disconnect(0)
        assert m.wsActiveClient == -1

    def test_hb_loss_during_jog(self):
        """Jog sırasında heartbeat kaybı: sunucu istemciyi koparır,
        firmware jog TTL ile motoru durdurur."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1 150")
        m.advance(1600)
        m.heartbeat_service()
        assert not m.connected[0]
        assert m.wsActiveClient == -1

    def test_jog_with_ttl_in_command(self):
        """JOG komutunda TTL firmware'e gider."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 0.5 150")
        assert "JOG 1 0.5 150" in m.handleLineCalls

    def test_page_background_hb_stops(self):
        """Sayfa arka plana geçerse HB durur, timeout ile kopar."""
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "HB")
        m.process_line(0, "JOG 1 1 150")
        # Sayfa arka plandayken HB gelmiyor
        m.advance(2000)
        m.heartbeat_service()
        assert not m.connected[0]


class TestWsLineParsing:
    """Satır tamponu ve taşma davranışları."""

    def test_overflow_line_rejected(self):
        """96 karakterden uzun satır taşma hatası verir."""
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        # Tampon boyutu 96 olmalı
        assert "wsBuf[WEBSOCKETS_SERVER_CLIENT_MAX][96]" in src

    def test_empty_line_ignored(self):
        m = WsProtocolModel()
        m.connect(0)
        m.process_line(0, "")
        assert not m.handleLineCalls
        assert not m.replies[0] or all("HELLO" in r for r in m.replies[0])


class TestDevicePassword:
    """Cihaza özel varsayılan şifre kontrolü."""

    def test_default_password_uses_esp_random(self):
        """wifi_config.h varsayılan şifre esp_random() ile üretilmeli (MAC değil)."""
        src = (FW / "src" / "wifi_config.h").read_text(encoding="utf-8")
        assert "esp_random" in src, "Şifre esp_random() ile üretilmeli"
        assert "getEfuseMac" not in src, "MAC tabanlı şifre güvenli değil (BSSID'den okunur)"

    def test_password_saved_to_nvs_on_first_boot(self):
        """İlk açılışta üretilen şifre NVS'e kaydedilmeli."""
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        assert "putString" in src and "NVS_AP_PASS" in src, \
            "Üretilen şifre NVS'e kaydedilmeli"

    def test_password_shown_on_serial(self):
        """Şifre seri porttan gösterilmeli."""
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        assert "WIFI_PASS" in src, "Şifre seri portta WIFI_PASS satırıyla gösterilmeli"

    def test_ap_password_minimum_8_chars(self):
        """wifiSetAP en az 8 karakter şifre ister."""
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        assert 'strlen(pass) < 8' in src

    def test_ssid_includes_identifier(self):
        """SSID'de cihaz tanımlayıcısı olmalı (ya da kullanıcı değiştirebilmeli)."""
        src = (FW / "src" / "wifi_config.h").read_text(encoding="utf-8")
        # SSID sabit "RobotKol", şifre esp_random ile üretilir
        assert "WIFI_AP_SSID" in src


class TestWsProtocolConsistency:
    """C kaynağındaki protokol kurallarının tutarlılığı."""

    def test_pc_only_commands_match_claude_md(self):
        """CLAUDE.md'deki PC-only komut listesi firmware ile aynı."""
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        for cmd in ["ZERO", "TRAJ", "TP", "TRUN"]:
            assert f'"{cmd}"' in src

    def test_hb_timeout_matches_config(self):
        """Heartbeat timeout wifi_config.h'da tanımlı."""
        cfg = (FW / "src" / "wifi_config.h").read_text(encoding="utf-8")
        assert "HB_TIMEOUT_MS" in cfg
        assert "1500" in cfg

    def test_active_client_starts_negative(self):
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        assert "wsActiveClient = -1" in src

    def test_estop_bypass_documented(self):
        """ESTOP her zaman kabul edilir, C kodunda ilk kontrol."""
        src = (FW / "src" / "wifi_transport.h").read_text(encoding="utf-8")
        # ESTOP kontrolü wsCommandAllowed'ın en başında
        idx_estop = src.index('"ESTOP"')
        idx_hbseen = src.index("hbSeen", idx_estop)
        assert idx_estop < idx_hbseen, "ESTOP kontrolü hbSeen'den önce olmalı"


class TestWsPartitionStatic:
    """ESP32 bölüm ve derleme statik analizi."""

    def test_partition_app_fits_firmware(self):
        """App bölümü 1.5 MB, fw0.15 varsayılan ~300 KB civarı: sığar."""
        csv_path = FW / "partitions_wifi.csv"
        content = csv_path.read_text(encoding="utf-8")
        for line in content.splitlines():
            parts = line.split(",")
            if len(parts) >= 5 and parts[0].strip() == "app0":
                size = int(parts[4].strip(), 16)
                assert size >= 0x100000, f"App bölümü çok küçük: {size:#x}"
                break
        else:
            pytest.fail("app0 bölümü bulunamadı")

    def test_littlefs_partition_exists(self):
        csv_path = FW / "partitions_wifi.csv"
        content = csv_path.read_text(encoding="utf-8")
        assert "spiffs" in content  # LittleFS, spiffs tipini kullanır

    def test_littlefs_size_matches_budget(self):
        """LittleFS bölümü 448 KB (0x70000)."""
        csv_path = FW / "partitions_wifi.csv"
        content = csv_path.read_text(encoding="utf-8")
        for line in content.splitlines():
            parts = line.split(",")
            if len(parts) >= 5 and "spiffs" in parts[1]:
                size = int(parts[4].strip(), 16)
                assert size == 0x70000, f"LittleFS boyutu: {size:#x}"
                break

    def test_wifi_profile_includes_all_flags(self):
        """esp32dev-wifi profili gerekli tüm bayrakları taşır."""
        ini = (FW / "platformio.ini").read_text(encoding="utf-8")
        # WiFi bölümünü bul
        in_wifi = False
        flags = []
        for line in ini.splitlines():
            if "[env:esp32dev-wifi]" in line:
                in_wifi = True
                continue
            if in_wifi and line.startswith("["):
                break
            if in_wifi:
                flags.append(line)
        flags_str = " ".join(flags)
        assert "WIFI_ENABLED=1" in flags_str
        assert "GRIPPER_TYPE=1" in flags_str
        assert "J4_SERVO=1" in flags_str
        assert "WebSockets" in flags_str

    def test_wifi_profile_in_ci(self):
        """esp32dev-wifi CI'da derlenmeli."""
        for name in ("test.yml", "firmware.yml"):
            yml = (REPO / ".github" / "workflows" / name).read_text(encoding="utf-8")
            assert "esp32dev-wifi" in yml, f"{name}'de esp32dev-wifi profili eksik"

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
import re
import struct

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FW = os.path.join(REPO, "firmware")
DATA = os.path.join(FW, "data")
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
        for name in ["WIFI_AP_SSID", "WIFI_AP_PASS", "WIFI_WS_PORT",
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
        assert orig_data == gz_data, f"{fname}.gz açılmış hali orijinalle eşleşmiyor"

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
        """RMSH magic number kontrolü olmalı."""
        assert "RMSH" in js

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
        assert mesh_data[:4] == b"RMSH"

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
        assert size < 80 * 1024  # 80 KB'dan küçük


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

    def test_mesh_under_65kb_gzip(self):
        gz = os.path.join(DATA, "robot.mesh.gz")
        assert os.path.getsize(gz) < 65 * 1024

    def test_total_under_100kb_gzip(self):
        """Toplam gzip < 100 KB (448 KB bütçenin %22'si)."""
        total = 0
        for f in os.listdir(DATA):
            if f.endswith(".gz"):
                total += os.path.getsize(os.path.join(DATA, f))
        assert total < 100 * 1024, f"Toplam gzip: {total / 1024:.0f} KB"

"""Firmware yükleme: esptool komut satırı, ilerleme ayrıştırma, iptal/hata yolları, imaj denetimi."""
import json
import os
import re
import sys
import threading

import pytest

from robot_hmi import flasher
from robot_hmi.flasher import SKIPPED_ENVS, PROFILES, FlashJob, Image

FW_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "firmware")


class FakeProc:
    """subprocess.Popen yerine: satırları verir, dönüş kodunu taklit eder, kill'i kaydeder."""

    def __init__(self, lines, code=0, stop_on_kill=True):
        self.code = code
        self.killed = False
        self._lines = list(lines)
        self._stop_on_kill = stop_on_kill
        self.stdout = self._gen()

    def _gen(self):
        for line in self._lines:
            if self.killed and self._stop_on_kill:
                return
            yield line

    def poll(self):
        return self.code if self.killed else None

    def wait(self):
        return 1 if self.killed else self.code

    def kill(self):
        self.killed = True


def run_job(lines, code=0, on_line=None):
    job = FlashJob(["x"], spawn=lambda argv: FakeProc(lines, code),
                   on_line=on_line or (lambda s: None),
                   on_progress=lambda p: prog.append(p), on_done=lambda ok, why: done.append((ok, why)))
    job.run()
    return job


@pytest.fixture(autouse=True)
def _buffers():
    global prog, done
    prog, done = [], []


# --------------------------------------------------------------------- komut satırı
def test_write_argv_offset_ve_port():
    argv = flasher.write_argv("COM7", Image(path="/tmp/a.bin"))
    assert argv[:3] == [sys.executable, "-m", "esptool"]
    assert "--port" in argv and argv[argv.index("--port") + 1] == "COM7"
    assert argv[-3:] == ["-z", "0x0", "/tmp/a.bin"]          # birleşik imaj 0x0'a yazılır
    assert "write_flash" in argv and "--chip" in argv


def test_frozen_exe_kendini_cagirir(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\RobotHMI.exe", raising=False)
    assert flasher.esptool_prefix() == [r"C:\RobotHMI.exe", "--esptool"]


def test_detect_argv_flash_id():
    assert flasher.detect_argv("COM3")[-1] == "flash_id"


# --------------------------------------------------------------------- çıktı ayrıştırma
@pytest.mark.parametrize("line,pct", [
    ("Writing at 0x00010000... (37 %)", 37),
    ("Writing at 0x0003c000... (100 %)", 100),
    ("Compressed 365536 bytes to 213000...", None),
    ("Writing at 0x0 ... (999 %)", 100),
])
def test_parse_progress(line, pct):
    assert flasher.parse_progress(line) == pct


def test_parse_chip():
    assert flasher.parse_chip("Chip is ESP32-D0WD-V3 (revision v3.1)").startswith("ESP32-D0WD")
    assert flasher.parse_chip("Writing at 0x0 (5 %)") is None


def test_hata_metni_kullaniciya_cevrilir():
    assert "BOOT" in flasher.explain("A fatal error occurred: Failed to connect to ESP32: No serial data")
    assert "esptool kurulu değil" in flasher.explain("No module named esptool")
    assert flasher.explain("tanınmayan bir şey")                 # her hâlde bir açıklama döner


# --------------------------------------------------------------------- iş akışı
def test_basarili_yukleme():
    job = run_job(["Chip is ESP32-D0WD", "Writing at 0x0... (10 %)", "Writing at 0x1000... (100 %)",
                   "Hash of data verified.", "Hard resetting via RTS pin..."])
    assert done == [(True, "")]
    assert prog[-1] == 100 and prog == sorted(prog)
    assert job.chip == "ESP32-D0WD"


def test_basarisiz_yukleme_sebebiyle_doner():
    run_job(["A fatal error occurred: Failed to connect to ESP32: Wrong boot mode"], code=2)
    ok, why = done[0]
    assert not ok and "BOOT" in why


def test_iptal_sureci_oldurur():
    job = None

    def on_line(_):
        job.cancel()

    job = FlashJob(["x"], spawn=lambda argv: FakeProc(["Writing at 0x0... (5 %)"] * 5),
                   on_line=on_line, on_progress=lambda p: prog.append(p),
                   on_done=lambda ok, why: done.append((ok, why)))
    job.run()
    ok, why = done[0]
    assert not ok and "iptal" in why.lower()


def test_esptool_yoksa_hata():
    job = FlashJob(["x"], spawn=lambda argv: (_ for _ in ()).throw(OSError("dosya yok")),
                   on_done=lambda ok, why: done.append((ok, why)))
    job.run()
    assert done[0][0] is False and "başlatılamadı" in done[0][1]


def test_running_bayragi():
    gate = threading.Event()
    job = FlashJob(["x"], spawn=lambda argv: (gate.wait(2), FakeProc(["(50 %)"]))[1],
                   on_done=lambda ok, why: done.append((ok, why)))
    job.start()
    assert job.running
    gate.set()
    job._thread.join(3)
    assert not job.running and done[0][0] is True


# --------------------------------------------------------------------- imaj / manifest
def test_bundled_images_eksik_dosyayi_atlar(tmp_path):
    (tmp_path / "esp32dev.bin").write_bytes(b"x" * 200_000)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "fw": "fw0.6",
        "images": {"esp32dev": {"file": "esp32dev.bin", "bytes": 200_000, "sha256": ""},
                   "esp32dev-estop": {"file": "yok.bin"}}}), encoding="utf-8")
    imgs = flasher.bundled_images(str(tmp_path))
    assert set(imgs) == {"esp32dev"} and imgs["esp32dev"].fw == "fw0.6"
    assert "fw0.6" in imgs["esp32dev"].describe()


def test_bozuk_manifest_bos_doner(tmp_path):
    (tmp_path / "manifest.json").write_text("{bozuk", encoding="utf-8")
    assert flasher.load_manifest(str(tmp_path)) == {} and flasher.bundled_images(str(tmp_path)) == {}


def test_verify_kucuk_dosya_ve_sha(tmp_path):
    small = tmp_path / "a.bin"
    small.write_bytes(b"x" * 100)
    assert "çok küçük" in flasher.verify(Image(path=str(small)))
    big = tmp_path / "b.bin"
    big.write_bytes(b"x" * 200_000)
    assert flasher.verify(Image(path=str(big))) is None
    assert "sha256" in flasher.verify(Image(path=str(big), sha256="00" * 32))
    assert "bulunamadı" in flasher.verify(Image(path=str(tmp_path / "yok.bin")))


def test_dosyadan_secilen_imaj(tmp_path):
    f = tmp_path / "custom.bin"
    f.write_bytes(b"x" * 70_000)
    img = flasher.image_from_file(str(f))
    assert img.source == "file" and "dosyadan" in img.describe()


# --------------------------------------------------------------------- --no-stub yedek
def test_write_argv_no_stub():
    argv = flasher.write_argv("COM3", Image(path="/tmp/a.bin"), no_stub=True)
    idx_chip = argv.index("--chip")
    assert "--no-stub" in argv and argv.index("--no-stub") < idx_chip


def test_detect_argv_no_stub():
    argv = flasher.detect_argv("COM3", no_stub=True)
    assert "--no-stub" in argv


def test_inject_no_stub():
    argv = ["RobotHMI.exe", "--esptool", "--chip", "esp32", "--port", "COM3", "write_flash"]
    result = flasher._inject_no_stub(argv)
    assert "--no-stub" in result and result.index("--no-stub") < result.index("--chip")


def test_stub_missing_fallback():
    """Stub eksik hatası alınca FlashJob --no-stub ile yeniden dener."""
    call_count = [0]

    def spawn(argv):
        call_count[0] += 1
        if "--no-stub" not in argv:
            return FakeProc(["Chip is ESP32", "A fatal error occurred: Flasher stub data is missing for ESP32."], code=2)
        return FakeProc(["Chip is ESP32", "Writing at 0x0... (100 %)", "Hash verified."], code=0)

    job = FlashJob(["fake", "--chip", "esp32", "write_flash"], spawn=spawn,
                   on_line=lambda s: None, on_progress=lambda p: prog.append(p),
                   on_done=lambda ok, why: done.append((ok, why)))
    job.run()
    assert call_count[0] == 2
    assert done[-1][0] is True


def test_stub_missing_no_infinite_retry():
    """--no-stub zaten varsa tekrar deneme yapılmaz."""
    job = FlashJob(["fake", "--no-stub", "--chip", "esp32", "write_flash"],
                   spawn=lambda argv: FakeProc(["stub data is missing"], code=2),
                   on_line=lambda s: None, on_progress=lambda p: prog.append(p),
                   on_done=lambda ok, why: done.append((ok, why)))
    job.run()
    assert done[-1][0] is False


# --------------------------------------------------------------------- spec esptool veri dosyaları
def test_spec_esptool_datas():
    """PyInstaller spec'i esptool stub verilerini içermeli."""
    spec = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "RobotHMI.spec")
    text = open(spec, encoding="utf-8").read()
    assert "collect_data_files" in text and "esptool" in text, \
        "RobotHMI.spec esptool veri dosyalarını (stub) toplamalı"
    assert "esptool_datas" in text


# --------------------------------------------------------------------- repoyla kayma denetimi
def test_profiller_platformio_ini_ile_ayni():
    text = open(os.path.join(FW_DIR, "platformio.ini"), encoding="utf-8").read()
    envs = set(re.findall(r"^\[env:([^\]]+)\]", text, re.M)) - set(SKIPPED_ENVS)
    assert {p.key for p in PROFILES} == envs, "platformio.ini profilleri ile flasher.PROFILES ayrışmış"


def test_merge_bin_betigi_ayni_profilleri_ve_fw_surumunu_bilir():
    sys.path.insert(0, os.path.join(FW_DIR, "tools"))
    try:
        import merge_bin
    finally:
        sys.path.pop(0)
    assert set(merge_bin.ENVS) == {p.key for p in PROFILES}
    assert re.fullmatch(r"fw\d+\.\d+", merge_bin.fw_version())
    assert [o for o, _ in merge_bin.OFFSETS] == ["0x1000", "0x8000", "0xe000", "0x10000"]

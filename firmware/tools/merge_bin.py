#!/usr/bin/env python3
"""PlatformIO çıktısından tek parça (birleşik) firmware imajı üretir.

Arayüzdeki "Firmware yükleme" kartı bootloader, bölüm tablosu ve uygulamayı ayrı ayrı değil
tek dosya olarak 0x0'a yazar; bu betik o dosyayı ve yanındaki manifest.json'u hazırlar.
GitHub Actions (.github/workflows/firmware.yml) her profil için çağırır.

    python firmware/tools/merge_bin.py --out hmi/robot_hmi/assets/firmware

ESP32 (4 MB) yerleşimi: 0x1000 bootloader, 0x8000 bölüm tablosu, 0xe000 boot_app0, 0x10000 uygulama.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time

ENVS = ("esp32dev", "esp32dev-estop", "esp32dev-joystick", "esp32dev-estop-joystick", "esp32dev-akim-test",
        "esp32dev-gripper")
HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.dirname(HERE)
OFFSETS = (("0x1000", "bootloader.bin"), ("0x8000", "partitions.bin"),
           ("0xe000", "boot_app0.bin"), ("0x10000", "firmware.bin"))


def fw_version() -> str:
    """BOOT satırındaki sürüm (tek kaynak: src/main.cpp)."""
    with open(os.path.join(FIRMWARE, "src", "main.cpp"), encoding="utf-8") as f:
        m = re.search(r"BOOT robot-kol (fw[\d.]+)", f.read())
    return m.group(1) if m else "fw?"


def find_boot_app0() -> str:
    pat = os.path.join(os.path.expanduser("~"), ".platformio", "packages",
                       "framework-arduinoespressif32*", "tools", "partitions", "boot_app0.bin")
    hits = sorted(glob.glob(pat))
    if not hits:
        sys.exit("boot_app0.bin bulunamadı: --boot-app0 ile yolunu verin")
    return hits[0]


def merge(env: str, build_dir: str, boot_app0: str, out_dir: str) -> dict:
    src = os.path.join(build_dir, env)
    parts = []
    for offset, name in OFFSETS:
        path = boot_app0 if name == "boot_app0.bin" else os.path.join(src, name)
        if not os.path.isfile(path):
            sys.exit(f"{env}: {path} yok (önce `pio run -e {env}`)")
        parts += [offset, path]
    out = os.path.join(out_dir, f"{env}.bin")
    argv = [sys.executable, "-m", "esptool", "--chip", "esp32", "merge_bin", "-o", out,
            "--flash_mode", "dio", "--flash_freq", "40m", "--flash_size", "4MB", *parts]
    subprocess.run(argv, check=True)
    data = open(out, "rb").read()
    return {"file": os.path.basename(out), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Birleşik ESP32 firmware imajı + manifest")
    ap.add_argument("--build-dir", default=os.path.join(FIRMWARE, ".pio", "build"))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(FIRMWARE), "hmi", "robot_hmi",
                                                  "assets", "firmware"))
    ap.add_argument("--envs", default=",".join(ENVS))
    ap.add_argument("--boot-app0", default="")
    a = ap.parse_args(argv)

    os.makedirs(a.out, exist_ok=True)
    boot_app0 = a.boot_app0 or find_boot_app0()
    images = {env: merge(env, a.build_dir, boot_app0, a.out) for env in a.envs.split(",") if env}
    man = {"fw": fw_version(), "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "images": images}
    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    for env, rec in images.items():
        print(f"{env}: {rec['bytes'] / 1024:.0f} KB  {rec['sha256'][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

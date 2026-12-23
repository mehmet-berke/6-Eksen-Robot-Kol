"""Gerçek firmware (firmware/src/main.cpp) masaüstünde derlenir ve seri port gibi kullanılır.

İki kip:
  * `build()`            -> toplu senaryo koşturucu (test_firmware_sim.py)
  * `FirmwareSimTransport` -> ITransport: RobotController'ı gerçek firmware koduna bağlar
    (test_endtoend.py). Böylece protokol sözleşmesi iki ayrı taklit üzerinden değil,
    arayüzün kendi kodu ile firmware'in kendi kodu arasında sınanır.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from typing import List, Optional

import pytest

from robot_hmi.transport import ITransport, TransportError

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FW = os.path.join(ROOT, "firmware")
SRC = os.path.join(FW, "test", "host", "sim_main.cpp")
INC = os.path.join(FW, "test", "host")


def compiler() -> Optional[List[str]]:
    if os.environ.get("CXX"):
        return [os.environ["CXX"]]
    try:
        import ziglang  # noqa: F401
        return [sys.executable, "-m", "ziglang", "c++"]
    except ImportError:
        pass
    for c in ("g++", "clang++"):
        if shutil.which(c):
            return [c]
    return None


def build(tmp_dir, *flags) -> str:
    """Firmware'i derler ve çalıştırılabilir dosyanın yolunu döner."""
    cxx = compiler()
    if not cxx:
        pytest.skip("C++ derleyici yok (pip install ziglang)")
    exe = os.path.join(str(tmp_dir), "fwsim.exe" if os.name == "nt" else "fwsim")
    r = subprocess.run(cxx + [*flags, "-std=c++17", "-O1", "-Wall", "-Werror", "-o", exe, SRC, "-I", INC],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return exe


class FirmwareSimTransport(ITransport):
    """Derlenmiş firmware'i alt süreç olarak çalıştırır; stdin/stdout seri hattı yerine geçer.

    Gerçek zamanlıdır: firmware'in simülasyon saati duvar saatini takip eder, yani
    heartbeat, jog TTL ve yörünge zamanlaması gerçek sürelerle sınanır.
    """

    def __init__(self, exe: str, init_lines: tuple = ()):
        self.name = "FWSIM"
        self._exe = exe
        self._init = init_lines          # süreç açılır açılmaz gönderilir (ör. "!PIN 4 0")
        self.deaf = False                # true: yazılanlar hatta çıkmaz (HMI susmuş gibi)
        self._p: Optional[subprocess.Popen] = None
        self._lines: List[str] = []
        self._lock = threading.Lock()
        self._reader: Optional[threading.Thread] = None
        self._dead = ""

    def open(self) -> None:
        if os.name == "nt":                                  # poll()/read() POSIX
            pytest.skip("etkileşimli firmware simülasyonu yalnızca POSIX'te")
        self._p = subprocess.Popen([self._exe, "-i"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   text=True, bufsize=1)
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()
        for line in self._init:
            self.write(line)

    def _pump(self):
        p = self._p
        assert p is not None and p.stdout is not None
        for line in p.stdout:
            with self._lock:
                self._lines.append(line.rstrip("\r\n"))

    def close(self) -> None:
        p, self._p = self._p, None
        if p:
            try:
                if p.stdin:
                    p.stdin.close()
            except Exception:
                pass
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()

    @property
    def is_open(self) -> bool:
        return bool(self._p and self._p.poll() is None)

    def write(self, text: str) -> None:
        p = self._p
        if p is None or p.poll() is not None or p.stdin is None:
            raise TransportError(self._dead or "Firmware süreci kapandı")
        if self.deaf:
            return
        try:
            p.stdin.write(text + "\n")
            p.stdin.flush()
        except OSError as e:
            raise TransportError(str(e)) from e

    def read_lines(self) -> List[str]:
        if self._p is None:
            raise TransportError("Kapalı")
        with self._lock:
            out, self._lines = self._lines, []
        return out

    # -- test yardımcıları ------------------------------------------------
    def set_pin(self, gpio: int, level: int) -> None:
        """Fiziksel buton/pin seviyesi (E-STOP için GPIO34: basılı = 1)."""
        self.write(f"!PIN {gpio} {level}")

    def pull_cable(self) -> None:
        """USB çekildi: süreci öldür, yazma TransportError versin."""
        p = self._p
        self._dead = "USB çekildi"
        if p:
            p.kill()
            p.wait(timeout=2)

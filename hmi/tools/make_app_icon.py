"""Logodan simge dosyalarını üretir: assets/app.ico (exe, kurulum, görev çubuğu) ve assets/logo.png.

Kaynak: assets/logo.svg (32 px ve üstü) ve assets/logo-small.svg (16-24 px). Çizim uygulamanın kendi
simgesiyle aynı yoldan geçer (robot_hmi.ui.icons.render_app_icon, QtSvg), ek paket gerekmez.

    python tools/make_app_icon.py          (hmi klasöründen)
"""
from __future__ import annotations

import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HMI = os.path.dirname(HERE)
ASSETS = os.path.join(HMI, "robot_hmi", "assets")
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def _dib(size: int, bgra: bytes) -> bytes:
    """32 bit BMP karesi: BITMAPINFOHEADER + alt satırdan başlayan BGRA + saydamlık (AND) maskesi."""
    row = size * 4
    pixels = b"".join(bgra[y * row:(y + 1) * row] for y in range(size - 1, -1, -1))
    mask = b"\0" * (((size + 31) // 32) * 4 * size)
    head = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0)
    return head + pixels + mask


def write_ico(path: str, bgra: dict[int, bytes], png256: bytes) -> None:
    """Çok boyutlu ICO: 256 px PNG, küçükler 32 bit BMP (her Windows aracı ve Inno Setup okur).

    bgra: boyut -> üstten başlayan satırlarla BGRA ham piksel (size*size*4 bayt).
    """
    frames = {s: _dib(s, px) for s, px in bgra.items() if s < 256}
    frames[256] = png256
    sizes = sorted(frames)
    off = 6 + 16 * len(sizes)
    dirs, blobs = b"", b""
    for s in sizes:
        data = frames[s]
        dirs += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), off + len(blobs))
        blobs += data
    with open(path, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(sizes)) + dirs + blobs)


def read_ico_sizes(path: str) -> list[int]:
    with open(path, "rb") as f:
        data = f.read()
    _, kind, n = struct.unpack_from("<HHH", data, 0)
    assert kind == 1, "ICO değil"
    out = []
    for i in range(n):
        w, h, _c, _r, _p, bpp, size, off = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert off + size <= len(data), "kare dosya dışına taşıyor"
        assert bpp == 32
        out.append(w or 256)
    return out


def _image(size: int):
    from PySide6.QtGui import QImage
    from robot_hmi.ui.icons import render_app_icon
    return render_app_icon(size).convertToFormat(QImage.Format_ARGB32)  # bellekte BGRA (little endian)


def _bgra(size: int) -> bytes:
    img = _image(size)
    return b"".join(bytes(img.constScanLine(y))[:size * 4] for y in range(size))


def _png(size: int) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    _image(size).save(buf, "PNG")
    return bytes(ba)


def build(out_dir: str = ASSETS) -> tuple[str, str]:
    sys.path.insert(0, HMI)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    ico = os.path.join(out_dir, "app.ico")
    write_ico(ico, {s: _bgra(s) for s in ICO_SIZES if s < 256}, _png(256))
    png = os.path.join(out_dir, "logo.png")
    with open(png, "wb") as f:
        f.write(_png(512))
    return ico, png


if __name__ == "__main__":
    for p in build():
        print("yazıldı:", os.path.relpath(p, HMI))

"""Ayar yedeği: kinematik ayar, kalibrasyon, programlar ve arayüz tercihleri tek .zip dosyasında.

Saf modül (Qt yok). Tercihler (hmi.ini) arayüzden sözlük olarak gelir ve geri yüklemede sözlük olarak
döner; erişim anahtarı gibi gizli alanlar yedeğe hiç girmez. Her dosyanın SHA256'sı manifest.json'da:
bozuk ya da elle değiştirilmiş yedek geri yüklenmez. Geri yüklemeden önce mevcut durum otomatik yedeklenir.
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import time
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .config import VERSION, data_dir
from .kinematics import KinematicModel, atomic_write_text, migrate_design, save_model, user_config_path
from .program import Program

MANIFEST = "manifest.json"
FORMAT = 1
CONFIG_NAME = "robot_config.json"
CAL_NAME = "calibration.json"
PREFS_NAME = "prefs.json"
PROGRAM_DIR = "programs"
MAX_FILE_BYTES = 4 * 1024 * 1024          # tek dosya; yedekte büyük kayıtlar yok
# Yedeğe girmeyen tercihler: gizli (erişim anahtarı, Mühendis PIN özeti) ve bu bilgisayara özgü (pencere, port)
PREF_EXCLUDE_PREFIXES = ("update/token", "auth/", "window/", "link/")


def backup_dir() -> str:
    return os.path.join(data_dir(), "backups")


def default_backup_path(prefix: str = "yedek") -> str:
    return os.path.join(backup_dir(), f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.zip")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def public_prefs(prefs: Optional[Dict[str, object]]) -> Dict[str, str]:
    """Yedeklenebilir tercihler: gizli ve bilgisayara özgü anahtarlar çıkarılır, değerler metne çevrilir."""
    out = {}
    for k, v in (prefs or {}).items():
        if any(k == p or k.startswith(p) for p in PREF_EXCLUDE_PREFIXES):
            continue
        if isinstance(v, (str, int, float, bool)):
            out[str(k)] = str(v).lower() if isinstance(v, bool) else str(v)
    return out


def _collect(prefs: Optional[Dict[str, object]]) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    try:
        with open(user_config_path(), "rb") as f:
            files[CONFIG_NAME] = f.read()
    except OSError:
        files[CONFIG_NAME] = KinematicModel().to_json().encode("utf-8")     # hiç kaydedilmemiş: varsayılan
    cal = os.path.join(data_dir(), CAL_NAME)
    if os.path.isfile(cal):
        with open(cal, "rb") as f:
            files[CAL_NAME] = f.read()
    pdir = os.path.join(data_dir(), PROGRAM_DIR)
    if os.path.isdir(pdir):
        for name in sorted(os.listdir(pdir)):
            p = os.path.join(pdir, name)
            if name.lower().endswith(".json") and os.path.isfile(p) and os.path.getsize(p) <= MAX_FILE_BYTES:
                with open(p, "rb") as f:
                    files[f"{PROGRAM_DIR}/{name}"] = f.read()
    files[PREFS_NAME] = json.dumps(public_prefs(prefs), indent=2, ensure_ascii=False).encode("utf-8")
    return files


def make_backup(path: Optional[str] = None, prefs: Optional[Dict[str, object]] = None,
                note: str = "") -> str:
    """Yedek .zip yazar ve yolunu döner (yarım dosya bırakmaz)."""
    path = path or default_backup_path()
    files = _collect(prefs)
    manifest = {"format": FORMAT, "app_version": VERSION, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "note": note, "files": {n: _sha(b) for n, b in files.items()}}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False))
        for n, b in files.items():
            z.writestr(n, b)
    os.replace(tmp, path)
    return path


@dataclass
class BackupInfo:
    ok: bool
    reason: str = ""
    created: str = ""
    app_version: str = ""
    model: Optional[KinematicModel] = None
    programs: List[str] = field(default_factory=list)
    has_calibration: bool = False
    prefs: Dict[str, str] = field(default_factory=dict)
    files: Dict[str, bytes] = field(default_factory=dict)

    @property
    def summary(self) -> str:
        parts = ["kinematik ayar"]
        if self.has_calibration:
            parts.append("kalibrasyon")
        if self.programs:
            parts.append(f"{len(self.programs)} program")
        if self.prefs:
            parts.append(f"{len(self.prefs)} tercih")
        return ", ".join(parts)


def _safe_name(name: str) -> bool:
    """Yalnız beklenen düz adlar: '..', mutlak yol ve alt klasör (programs/ dışında) reddedilir."""
    if not name or name.startswith("/") or "\\" in name or ":" in name:
        return False
    norm = posixpath.normpath(name)
    if norm != name or norm.startswith(".."):
        return False
    if name in (MANIFEST, CONFIG_NAME, CAL_NAME, PREFS_NAME):
        return True
    head, _, tail = name.partition("/")
    return head == PROGRAM_DIR and tail and "/" not in tail and tail.lower().endswith(".json")


def inspect_backup(path: str) -> BackupInfo:
    """Yedeği açar ve doğrular (dosyaya hiçbir şey yazmaz)."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if MANIFEST not in names:
                return BackupInfo(False, "Yedek değil: manifest.json yok")
            bad = [n for n in names if not _safe_name(n)]
            if bad:
                return BackupInfo(False, f"Yedekte beklenmeyen dosya: {bad[0]}")
            for info in z.infolist():
                if info.file_size > MAX_FILE_BYTES:
                    return BackupInfo(False, f"Yedekteki dosya çok büyük: {info.filename}")
            manifest = json.loads(z.read(MANIFEST).decode("utf-8"))
            if not isinstance(manifest, dict) or int(manifest.get("format", 0)) > FORMAT:
                return BackupInfo(False, "Yedek daha yeni bir sürümle alınmış; uygulamayı güncelleyin")
            want = manifest.get("files") or {}
            files = {n: z.read(n) for n in names if n != MANIFEST}
    except (OSError, zipfile.BadZipFile, ValueError, UnicodeDecodeError) as e:
        return BackupInfo(False, f"Yedek okunamadı: {e}")
    if set(want) != set(files):
        return BackupInfo(False, "Yedekteki dosya listesi manifestle uyuşmuyor")
    for n, b in files.items():
        if _sha(b) != str(want[n]).lower():
            return BackupInfo(False, f"Yedek bozuk ya da değiştirilmiş ({n}: SHA256 uyuşmuyor)")
    if CONFIG_NAME not in files:
        return BackupInfo(False, "Yedekte kinematik ayar yok")
    try:
        d, _ = migrate_design(json.loads(files[CONFIG_NAME].decode("utf-8")))
        model = KinematicModel.from_dict(d)
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        return BackupInfo(False, f"Yedekteki kinematik ayar geçersiz: {e}")
    programs = []
    for n, b in files.items():
        if n.startswith(PROGRAM_DIR + "/"):
            try:
                Program.from_json(b.decode("utf-8"))
            except (ValueError, KeyError, TypeError, UnicodeDecodeError) as e:
                return BackupInfo(False, f"Yedekteki program geçersiz ({n}): {e}")
            programs.append(n.split("/", 1)[1])
    if CAL_NAME in files:
        try:
            json.loads(files[CAL_NAME].decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            return BackupInfo(False, f"Yedekteki kalibrasyon geçersiz: {e}")
    prefs: Dict[str, str] = {}
    if PREFS_NAME in files:
        try:
            raw = json.loads(files[PREFS_NAME].decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            return BackupInfo(False, f"Yedekteki tercihler geçersiz: {e}")
        prefs = public_prefs(raw if isinstance(raw, dict) else {})
    return BackupInfo(True, "", str(manifest.get("created", "")), str(manifest.get("app_version", "")),
                      model, sorted(programs), CAL_NAME in files, prefs, files)


def restore_backup(info: BackupInfo, prefs: Optional[Dict[str, object]] = None) -> str:
    """Doğrulanmış yedeği yazar. Önce mevcut durumun otomatik yedeğini alır ve onun yolunu döner.

    Programlar aynı adlıysa üzerine yazılır, yedekte olmayan programlar silinmez. Tercihler burada
    yazılmaz: dönen BackupInfo.prefs arayüzde uygulanır (hmi.ini QSettings üzerinden)."""
    if not info.ok or info.model is None:
        raise ValueError(info.reason or "Geçersiz yedek")
    before = make_backup(default_backup_path("geri_yukleme_oncesi"), prefs, note="geri yüklemeden önce otomatik")
    save_model(info.model, source="Yedekten geri yükleme")
    if CAL_NAME in info.files:
        atomic_write_text(os.path.join(data_dir(), CAL_NAME), info.files[CAL_NAME].decode("utf-8"))
    pdir = os.path.join(data_dir(), PROGRAM_DIR)
    for n, b in info.files.items():
        if n.startswith(PROGRAM_DIR + "/"):
            atomic_write_text(os.path.join(pdir, n.split("/", 1)[1]), b.decode("utf-8"))
    return before

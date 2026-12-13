"""Windows kurulum paketi betiği (installer/RobotHMI.iss) tutarlılık denetimi.

Inno Setup derleyicisi yalnızca Windows'ta çalışır, bu yüzden paket burada derlenmez;
bu testler betiğin repoyla birlikte kaymasını engeller: dosya yolları, sürüm, komut satırı
bayrağı ve kaldırmada kullanıcı verisinin korunması.
"""
import os
import re

import pytest

from robot_hmi.config import APP_VERSION

HMI = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ISS_PATH = os.path.join(HMI, "installer", "RobotHMI.iss")


@pytest.fixture(scope="module")
def iss():
    with open(ISS_PATH, encoding="utf-8") as f:
        return f.read()


def _define(iss, name):
    m = re.search(r'#define\s+' + name + r'\s+"([^"]*)"', iss)
    return m.group(1) if m else None


def _expand(iss, text):
    """Betikteki {#AppExe} gibi önişlemci sabitlerini yerine koyar."""
    for name, value in re.findall(r'#define\s+(\w+)\s+"([^"]*)"', iss):
        text = text.replace("{#" + name + "}", value)
    return text


def _sources(iss):
    return [_expand(iss, s) for s in re.findall(r"^Source:\s*\"([^\"]+)\"", iss, re.M)]


def _directive(iss, name):
    m = re.search(r"^" + name + r"=(.*)$", iss, re.M)
    return m.group(1).strip() if m else None


def test_installer_script_exists():
    assert os.path.isfile(ISS_PATH)
    assert os.path.isfile(os.path.join(HMI, "build_installer.bat"))


def test_default_version_matches_app(iss):
    """/DAppVersion verilmeden derlenirse bile sürüm uygulamayla aynı olmalı."""
    m = re.search(r'#ifndef AppVersion\s*\n\s*#define AppVersion "([^"]+)"', iss)
    assert m, "AppVersion varsayılanı yok"
    assert m.group(1) == APP_VERSION, f"iss {m.group(1)} != config.py {APP_VERSION}"


def test_app_id_is_a_fixed_guid(iss):
    """AppId değişirse Windows yükseltmeyi tanımaz, yan yana iki kurulum olur."""
    app_id = _directive(iss, "AppId")
    assert re.fullmatch(r"\{\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}", app_id), app_id


def test_referenced_files_exist(iss):
    """[Files] ve ikon yolları gerçekten var (dist\\RobotHMI.exe derlemede üretilir)."""
    sources = _sources(iss)
    assert sources
    for rel in sources + [_directive(iss, "SetupIconFile")]:
        if "dist\\" in rel:                        # PyInstaller çıktısı: derlemeden önce yok
            continue
        path = os.path.join(HMI, "installer", *rel.split("\\"))
        assert os.path.isfile(os.path.normpath(path)), rel


def test_packages_the_pyinstaller_exe(iss):
    assert any(s.endswith("dist\\RobotHMI.exe") for s in _sources(iss)), _sources(iss)
    with open(os.path.join(HMI, "RobotHMI.spec"), encoding="utf-8") as f:
        assert 'name="RobotHMI"' in f.read()       # exe adı betikle aynı olmalı


def test_no_admin_rights_required(iss):
    """Kurulum yoneticilik istemez: uygulama %APPDATA% kullanır, UAC'ye gerek yok."""
    assert _directive(iss, "PrivilegesRequired") == "lowest"


def test_mock_shortcut_uses_supported_flag(iss):
    """MOCK kısayolu uygulamanın gerçekten tanıdığı bayrağı vermeli."""
    icons = re.findall(r"^Name:.*Parameters:\s*\"([^\"]*)\"", iss, re.M)
    assert "--mock" in icons
    with open(os.path.join(HMI, "robot_hmi", "app.py"), encoding="utf-8") as f:
        assert '"--mock"' in f.read()


def test_uninstall_keeps_user_data_by_default(iss):
    """Kaydedilmiş programlar ve ölçülmüş kinematik ayarları kazara silinmemeli."""
    assert "{userappdata}\\RobotHMI" in iss
    assert "MB_DEFBUTTON2" in iss                  # onay penceresinde varsayılan "Hayır"
    deletes = re.findall(r"^Type:\s*filesandordirs;\s*Name:\s*\"([^\"]+)\"", iss, re.M)
    assert all("userappdata" not in d for d in deletes), deletes


def test_silent_uninstall_keeps_user_data(iss):
    """Düz MsgBox, /SUPPRESSMSGBOXES ile IDYES döndürür: sessiz kaldırma veriyi SİLER.

    Gerçek Windows denemesinde tam olarak bu oldu; kaydedilmiş programlar uçtu.
    SuppressibleMsgBox, soru sorulamadığında son argümandaki cevabı (IDNO) döndürür.
    """
    code = iss[iss.index("[Code]"):]
    assert "SuppressibleMsgBox" in code, "düz MsgBox sessiz kaldırmada veriyi siler"
    assert re.search(r"MB_DEFBUTTON2\s*,\s*IDNO", code), "bastırılmış cevap IDNO olmalı"
    assert not re.search(r"(?<!Suppressible)\bMsgBox\(", code), "kalan düz MsgBox çağrısı var"


def test_version_info_matches_app():
    """version_info.txt içindeki sürüm APP_VERSION ile aynı olmalı."""
    vi = os.path.join(HMI, "version_info.txt")
    with open(vi, encoding="utf-8") as f:
        txt = f.read()
    major, minor, patch = (int(x) for x in APP_VERSION.split("."))
    assert f"filevers=({major}, {minor}, {patch}," in txt
    assert f"prodvers=({major}, {minor}, {patch}," in txt
    assert f"'FileVersion', '{APP_VERSION}'" in txt
    assert f"'ProductVersion', '{APP_VERSION}'" in txt


def test_build_script_reads_version_from_app():
    with open(os.path.join(HMI, "build_installer.bat"), encoding="utf-8") as f:
        bat = f.read()
    assert "APP_VERSION" in bat and "/DAppVersion" in bat
    assert "jrsoftware.org" in bat                              # derleyici yoksa nereden kurulacağı
    # winget yöneticilik olmadan kurduğunda Inno Setup %LOCALAPPDATA%\Programs altına gider;
    # betik yalnızca PATH ve Program Files'a bakarsa derleyiciyi bulamaz.
    for root in ("%ProgramFiles(x86)%", "%ProgramFiles%", "%LOCALAPPDATA%\\Programs"):
        assert root + "\\Inno Setup 6\\ISCC.exe" in bat, root
    with open(os.path.join(HMI, "build_exe.bat"), encoding="utf-8") as f:
        assert "/quiet" in f.read()                             # build_installer.bat böyle çağırır


# ---------------------------------------------------------------- .bat betikleri
BATS = ("build_exe.bat", "build_installer.bat", "run_hmi.bat", "run_tests.bat")


@pytest.mark.parametrize("name", BATS)
def test_bat_error_blocks_actually_stop(name):
    """`|| ( echo ... ^& pause ^& exit /b 1 )` cmd'de çalışmaz: `^&` kaçışı yüzünden echo
    satırın tamamını düz metin yazar, `pause` ve `exit` hiç çalışmaz. Yani hata görmezden
    gelinir ve betik devam eder. Gerçek Windows denemesinde testler düşmesine rağmen exe
    üretildi; bu testin varlığı o kalıbın geri gelmesini engeller.
    """
    with open(os.path.join(HMI, name), encoding="utf-8") as f:
        bat = f.read()
    assert "^&" not in bat, f"{name}: parantez içinde `^&` kullanılmış, hata bloğu çalışmaz"


@pytest.mark.parametrize("name", ("build_exe.bat", "build_installer.bat"))
def test_build_stops_when_tests_fail(name):
    """Derleme betiklerindeki her hata bloğu gerçekten `exit /b 1` ile çıkmalı."""
    with open(os.path.join(HMI, name), encoding="utf-8") as f:
        lines = [ln.strip() for ln in f]
    blocks = [i for i, ln in enumerate(lines) if ln.endswith("|| (") or ln.endswith("yok (")]
    assert blocks, name
    for i in blocks:
        body = lines[i + 1:i + 6]
        assert "exit /b 1" in body, (name, lines[i], body)


def test_build_exe_runs_tests_before_packaging():
    with open(os.path.join(HMI, "build_exe.bat"), encoding="utf-8") as f:
        bat = f.read()
    assert bat.index("-m pytest") < bat.index("-m PyInstaller")      # testler exe'den önce koşar

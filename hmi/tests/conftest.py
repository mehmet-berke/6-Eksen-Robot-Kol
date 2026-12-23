import os
import sys
import tempfile

# Testler kullanıcının %APPDATA%'sına dokunmasın; arayüz testleri ekransız çalışsın.
os.environ["ROBOT_HMI_DATA"] = tempfile.mkdtemp(prefix="robot_hmi_test_")
# Testlerde otomatik güncelleme kapalı: açılan her pencere 4 sn sonra GitHub'a çıkıp yeni sürüm
# bulursa ~60 MB kurulum indiriyordu. Windows CI'da bu yük zamanlamaya bağlı arayüz testlerini
# (jog mesafesi, sayfa kayması) düşürüyordu. Güncelleyiciyi sınayan testler kendi sahte sunucusunu kurar.
with open(os.path.join(os.environ["ROBOT_HMI_DATA"], "hmi.ini"), "w", encoding="utf-8") as _f:
    _f.write("[update]\nauto=false\n")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import time  # noqa: E402

# Testler Mühendis rolünde başlar (uygulama Operatör başlar). Rol kısıtlarını sınayan testler
# controller.set_role / MainWindow.set_role ile Operatör'e geçer (tests/test_roller.py).
import robot_hmi.roles as _roles  # noqa: E402
_roles.START_ROLE = _roles.ENGINEER

import pytest  # noqa: E402


def wait_for(pred, timeout=3.0, step=0.01):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()


@pytest.fixture
def waiter():
    return wait_for

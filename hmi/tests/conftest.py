import os
import sys
import tempfile

# Testler kullanıcının %APPDATA%'sına dokunmasın; arayüz testleri ekransız çalışsın.
os.environ["ROBOT_HMI_DATA"] = tempfile.mkdtemp(prefix="robot_hmi_test_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import time  # noqa: E402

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

"""GitHub Actions betikleri: repoyla kaymasın (yollar, sürüm kaynağı, test adımı).

YAML ayrıştırıcısı geliştirme bağımlılığı değil; bu yüzden metin üzerinden denetlenir.
"""
import os

import pytest

from robot_hmi.config import APP_VERSION

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WF = os.path.join(ROOT, ".github", "workflows")


@pytest.fixture(scope="module")
def flows():
    return {name: open(os.path.join(WF, name), encoding="utf-8").read()
            for name in os.listdir(WF) if name.endswith((".yml", ".yaml"))}


def test_both_workflows_exist(flows):
    assert set(flows) == {"test.yml", "release.yml", "firmware.yml", "screenshots.yml"}


def test_screenshots_workflow_renders_base_and_branch(flows):
    """Arayüz değişikliklerinde önce/sonra ekran görüntüsü: aynı betik iki kopyada çalışır."""
    s = flows["screenshots.yml"]
    assert "tools/screenshots.py" in s and "--hmi" in s
    assert "robot_hmi/ui/**" in s


def test_test_workflow_runs_pytest_and_firmware_profiles(flows):
    t = flows["test.yml"]
    assert "python -m pytest -q tests" in t and "working-directory: hmi" in t
    assert "QT_QPA_PLATFORM: offscreen" in t
    assert "libegl1" in t                                  # Qt ekransız çalışsın
    for env in ("esp32dev", "esp32dev-estop", "esp32dev-joystick", "esp32dev-estop-joystick", "esp32dev-akim-test",
                "esp32dev-gripper"):
        assert f"-e {env}" in t


def test_release_workflow_builds_exe_and_installer(flows):
    r = flows["release.yml"]
    assert "python -m pytest -q tests" in r                # testler geçmeden paket yok
    assert "RobotHMI.spec" in r and "installer\\RobotHMI.iss" in r
    assert "hmi/dist/RobotHMI.exe" in r
    assert "hmi/installer/Output/RobotHMI-Setup-*.exe" in r
    assert "APP_VERSION" in r                              # sürüm koddan okunur, elle yazılmaz
    assert APP_VERSION not in r
    assert "windows-latest" in r


def test_release_workflow_publishes_dev_build_on_main(flows):
    """Uygulamanın geliştirme kanalı 'dev' yayınından güncellenir: akış onu üretmeli."""
    r = flows["release.yml"]
    assert "branches: [main]" in r and 'tags: ["v*"]' in r
    assert "tag_name: dev" in r and "prerelease: true" in r
    assert "latest.json" in r and "sha256" in r            # indirme doğrulaması için özet
    assert "hmi/latest.json" in r


def test_release_embeds_firmware_images(flows):
    """Firmware .bin'leri exe'ye gömülsün: elle kopyalamak gerekmesin."""
    r = flows["release.yml"]
    assert "needs: firmware" in r and "merge_bin.py" in r
    assert "hmi/robot_hmi/assets/firmware" in r


def test_updater_channel_matches_workflow_tag(flows):
    from robot_hmi.updater import DEV_TAG
    assert f"tag_name: {DEV_TAG}" in flows["release.yml"]


def test_referenced_paths_exist():
    for rel in ("hmi/RobotHMI.spec", "hmi/installer/RobotHMI.iss", "hmi/requirements.txt",
                "hmi/requirements-dev.txt", "firmware/platformio.ini"):
        assert os.path.isfile(os.path.join(ROOT, *rel.split("/"))), rel

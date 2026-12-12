@echo off
REM Tum testler: HMI cekirdegi, arayuz (ekransiz), firmware masaustu simulasyonu.
setlocal
cd /d "%~dp0"
if not exist requirements.txt (
    echo HATA: Bu dosya tek basina calistirilamaz. Tum repo klasoru gerekli.
    pause
    exit /b 1
)
if not exist .venv (
    echo Sanal ortam olusturuluyor...
    py -3 -m venv .venv || ( echo Python 3.10+ gerekli: https://www.python.org/downloads/ & pause & exit /b 1 )
)
.venv\Scripts\python -m pip install -q -r requirements.txt -r requirements-dev.txt || ( echo Kurulum hatasi & pause & exit /b 1 )
.venv\Scripts\python -m pytest -q tests
set RC=%ERRORLEVEL%
pause
exit /b %RC%

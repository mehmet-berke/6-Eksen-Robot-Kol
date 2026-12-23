@echo off
REM Robot Kol HMI - ilk calistirmada sanal ortam kurar, sonra uygulamayi acar.
REM Kullanim: cift tikla  |  Simulasyon icin: run_hmi.bat --mock
cd /d "%~dp0"
if not exist requirements.txt (
    echo HATA: Bu dosya tek basina calistirilamaz. Tum repo klasoru gerekli.
    echo GitHub ^> Code ^> Download ZIP, zip i cikar, hmi klasorundeki bat dosyasini ORADAN calistir.
    pause
    exit /b 1
)
if not exist .venv (
    echo [1/2] Sanal ortam olusturuluyor...
    py -3 -m venv .venv || (echo Python 3.10+ kurulu degil: https://www.python.org/downloads/ & pause & exit /b 1)
    echo [2/2] Bagimliliklar kuruluyor...
    .venv\Scripts\python -m pip install --upgrade pip
    .venv\Scripts\python -m pip install -r requirements.txt || (echo Kurulum hatasi & pause & exit /b 1)
    copy /y requirements.txt .venv\requirements.kurulu >nul
)
REM requirements.txt degistiyse (yeni kutuphane eklendiyse) eksikleri kur
fc /b requirements.txt .venv\requirements.kurulu >nul 2>nul || (
    echo Yeni bagimliliklar kuruluyor...
    .venv\Scripts\python -m pip install -r requirements.txt || (echo Kurulum hatasi & pause & exit /b 1)
    copy /y requirements.txt .venv\requirements.kurulu >nul
)
.venv\Scripts\python -m robot_hmi %*
if errorlevel 1 pause

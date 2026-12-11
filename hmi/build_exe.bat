@echo off
REM RobotHMI.exe uretir. Bir kez calistir, cikti: dist\\RobotHMI.exe
setlocal
cd /d "%~dp0"
if not exist requirements.txt (
    echo HATA: Bu dosya tek basina calistirilamaz. Tum repo klasoru gerekli.
    echo GitHub ^> Code ^> Download ZIP, zip i cikar, hmi klasorundeki bat dosyasini ORADAN calistir.
    pause
    exit /b 1
)

if not exist .venv (
    echo [1/3] Sanal ortam olusturuluyor...
    py -3 -m venv .venv || ( echo Python 3.10+ gerekli: https://www.python.org/downloads/ ^& pause ^& exit /b 1 )
)
echo [2/3] Bagimliliklar ve PyInstaller kuruluyor...
.venv\Scripts\python -m pip install --upgrade pip >nul
.venv\Scripts\python -m pip install -r requirements.txt pyinstaller || ( echo Kurulum hatasi ^& pause ^& exit /b 1 )
echo [3/3] EXE derleniyor (birkac dakika surebilir)...
.venv\Scripts\python -m PyInstaller --clean --noconfirm RobotHMI.spec || ( echo Derleme hatasi ^& pause ^& exit /b 1 )
echo.
echo ====================================================
echo  HAZIR:  %~dp0dist\RobotHMI.exe
echo  Cift tiklayarak calistirabilirsin. Donanimsiz denemek icin
echo  uygulamada port listesinden MOCK sec.
echo ====================================================
start "" explorer "%~dp0dist"
pause

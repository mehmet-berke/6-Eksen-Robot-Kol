@echo off
REM Windows kurulum paketi uretir: installer\Output\RobotHMI-Setup-<surum>.exe
REM Once testler kosar ve exe derlenir (build_exe.bat), sonra Inno Setup betigi derlenir.
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist installer\RobotHMI.iss (
    echo HATA: Bu dosya tek basina calistirilamaz. Tum repo klasoru gerekli.
    echo GitHub ^> Code ^> Download ZIP, zip i cikar, hmi klasorundeki bat dosyasini ORADAN calistir.
    pause
    exit /b 1
)

REM ---- 1) Inno Setup derleyicisini bul (paket uretmeden once: bosa exe derlenmesin)
set "ISCC="
for %%I in (iscc.exe) do if not "%%~$PATH:I"=="" set "ISCC=%%~$PATH:I"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
REM winget, Inno Setup'i yoneticilik olmadan kurarsa Program Files'a degil buraya koyar:
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo.
    echo HATA: Inno Setup bulunamadi ^(ISCC.exe^).
    echo Kur:  https://jrsoftware.org/isdl.php   ^(Inno Setup 6, ucretsiz^)
    echo Ya da:  winget install --id JRSoftware.InnoSetup
    echo Kurduktan sonra bu dosyayi yeniden calistir.
    echo.
    pause
    exit /b 1
)
echo Inno Setup: "!ISCC!"

REM ---- 2) EXE'yi derle (sanal ortam, bagimliliklar, testler, PyInstaller)
call build_exe.bat /quiet || (
    echo EXE derlenemedi, paket uretilmedi
    pause
    exit /b 1
)
if not exist dist\RobotHMI.exe (
    echo HATA: dist\RobotHMI.exe yok
    pause
    exit /b 1
)

REM ---- 3) Surumu uygulamanin kendisinden al (tek kaynak: robot_hmi\config.py)
for /f "delims=" %%V in ('.venv\Scripts\python -c "from robot_hmi.config import APP_VERSION; print(APP_VERSION)"') do set "VER=%%V"
if not defined VER (
    echo HATA: surum okunamadi
    pause
    exit /b 1
)
echo Surum: !VER!

REM ---- 4) Kurulum paketini derle
"!ISCC!" /Q "/DAppVersion=!VER!" installer\RobotHMI.iss || (
    echo Kurulum paketi derlenemedi
    pause
    exit /b 1
)

echo.
echo ====================================================
echo  HAZIR:  %~dp0installer\Output\RobotHMI-Setup-!VER!.exe
echo  Bu tek dosyayi herhangi bir Windows bilgisayara
echo  kopyalayip cift tiklamak yeterli: Python gerekmez,
echo  yoneticilik sormaz.
echo ====================================================
start "" explorer "%~dp0installer\Output"
pause

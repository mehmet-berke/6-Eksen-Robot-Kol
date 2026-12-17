; Robot Kol HMI - Windows kurulum paketi (Inno Setup 6)
;
; Derlemek icin: hmi\build_installer.bat  (testleri kosar, exe uretir, bu betigi derler)
; Elle: iscc /DAppVersion=1.10.2 installer\RobotHMI.iss   (hmi klasorunden)
;
; Kurulum yoneticilik istemez: uygulama kullanici klasorune kurulur ve
; ayarlarini %APPDATA%\RobotHMI altinda tutar.

#ifndef AppVersion
  #define AppVersion "1.10.2"
#endif

#define AppName "Robot Kol HMI"
#define AppExe "RobotHMI.exe"
#define AppPublisher "6 Eksen Robot Kol"
#define AppUrl "https://github.com/mehmet-berke/6-Eksen-Robot-Kol"

[Setup]
; AppId degismemeli: Windows yukseltmeyi bununla tanir (degisirse yan yana iki kurulum olur).
AppId={{7BD491C8-312D-44AD-9551-61D24DDA4257}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}
AppUpdatesURL={#AppUrl}/releases
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\RobotHMI
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Yoneticilik gerekmez: {autopf} kullanici klasorune cozulur, UAC penceresi cikmaz.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; x64 eski bir ad: Inno 6.3+ "x64compatible" tercih edip uyari veriyor, ama x64 her 6.x
; surumunde calisiyor. Uyari zararsiz; yeni ad eski Inno surumlerinde derlemeyi kirar.
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=Output
OutputBaseFilename=RobotHMI-Setup-{#AppVersion}
SetupIconFile=..\robot_hmi\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Uygulama acikken kurulum yapilirsa Windows dosyayi kilitler: kapatmasini iste.
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
tr.RunMock=MOCK simulatoru ile baslat (robot gerekmez)
tr.LaunchApp={#AppName} uygulamasini baslat
tr.KeepDataTitle=Ayarlar ve programlar
tr.RemoveData=Kaydedilmis programlari, ayarlari ve kayitlari da sil%n%n%1%n%nHayir derseniz dosyalar yerinde kalir ve yeniden kurulumda kullanilir.
en.RunMock=Start with the MOCK simulator (no robot needed)
en.LaunchApp=Launch {#AppName}
en.KeepDataTitle=Settings and programs
en.RemoveData=Also delete saved programs, settings and recordings%n%n%1%n%nChoose No to keep them for a future install.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Tek dosya PyInstaller cikti: butun bagimliliklar (Python, PySide6) icinde.
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\CLAUDE.md"; DestDir: "{app}\docs"; DestName: "Dokumantasyon.md"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{#AppName} (MOCK)"; Filename: "{app}\{#AppExe}"; Parameters: "--mock"; Comment: "{cm:RunMock}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Uygulamanin kendi urettigi dosyalar (kullanici verisi degil)
Type: filesandordirs; Name: "{app}\docs"

[Code]
// Kullanici verisi (%APPDATA%\RobotHMI) kaldirmada varsayilan olarak KALIR:
// kaydedilmis programlar ve olculmus kinematik ayarlari kazara silinmesin.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\RobotHMI');
    if DirExists(DataDir) then
      // SuppressibleMsgBox, /SILENT veya /SUPPRESSMSGBOXES ile soru sorulamadiginda son
      // argumandaki cevabi dondurur: IDNO, yani kullanici verisi KALIR. Duz MsgBox bu durumda
      // IDYES donuyordu ve sessiz kaldirma kaydedilmis programlari siliyordu (gercek denemede goruldu).
      if SuppressibleMsgBox(FmtMessage(CustomMessage('RemoveData'), [DataDir]),
                            mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;

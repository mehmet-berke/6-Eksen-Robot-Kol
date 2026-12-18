; Robot Kol HMI - Windows kurulum paketi (Inno Setup 6)
;
; Derlemek icin: hmi\build_installer.bat  (testleri kosar, exe uretir, bu betigi derler)
; Elle: iscc /DAppVersion=1.11.10 installer\RobotHMI.iss   (hmi klasorunden)
;
; Kurulum yoneticilik istemez: uygulama kullanici klasorune kurulur ve
; ayarlarini %APPDATA%\RobotHMI altinda tutar.

#ifndef AppVersion
  #define AppVersion "1.11.10"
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
; Acik uygulamayi Windows Restart Manager degil [Code] > PrepareToInstall kapatir.
; Restart Manager tek dosya PyInstaller exe'sinin pencereesiz ana surecini kapatamiyordu:
; "uygulamalar kapatilamadi" uyarisi, ardindan RobotHMI.exe uzerine yazarken "kod 5" (erisim reddedildi).
CloseApplications=no
RestartApplications=no
; Uygulama bu adla kurulumun surdugunu anlar ve kapanirken ikinci bir kurulum baslatmaz.
SetupMutex=RobotHMISetupMutex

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
tr.ForceClose={#AppName} 20 saniyede kapanmadi.%n%nZorla kapatilsin mi? Kaydedilmemis program degisiklikleri kaybolur; firmware yukleniyorsa ESP32 bos kalabilir.
tr.StillRunning={#AppName} hala acik. Uygulamayi kapatip (gerekirse Gorev Yoneticisi'nden RobotHMI.exe'yi sonlandirip) kurulumu yeniden baslatin.
en.ForceClose={#AppName} did not close within 20 seconds.%n%nForce it to close? Unsaved program changes will be lost; a firmware upload in progress may leave the ESP32 blank.
en.StillRunning={#AppName} is still running. Close it (end RobotHMI.exe in Task Manager if needed) and run Setup again.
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
; Uygulama icinden "Guncelle" ile baslatilan sessiz kurulum: bitince uygulamayi yeniden ac
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: RelaunchRequested

[UninstallDelete]
; Uygulamanin kendi urettigi dosyalar (kullanici verisi degil)
Type: filesandordirs; Name: "{app}\docs"

[Code]
// ------------------------------------------------------------------ acik uygulama
// Tek dosya PyInstaller exe'si iki RobotHMI.exe sureciyle calisir (pencereesiz ana surec + arayuz).
// Once uygulamanin kendisi kapanmasi beklenir (uygulama icinden guncellemede zaten kapaniyor),
// sonra pencereye kapat istegi (taskkill, /F yok: kaydedilmemis program sorusu cikabilir),
// en son kullaniciya sorularak zorla kapatilir. Sessiz kurulumda soru sorulamaz: zorla kapatilir.
function IsAppRunning(): Boolean;
var
  R: Integer;
begin
  Result := Exec(ExpandConstant('{cmd}'),
                 '/C tasklist /NH /FI "IMAGENAME eq {#AppExe}" | find /I "{#AppExe}" >nul',
                 '', SW_HIDE, ewWaitUntilTerminated, R) and (R = 0);
end;

function WaitAppExit(Seconds: Integer): Boolean;
var
  I: Integer;
begin
  for I := 1 to Seconds * 2 do
  begin
    if not IsAppRunning() then
    begin
      Result := True;
      exit;
    end;
    Sleep(500);
  end;
  Result := not IsAppRunning();
end;

procedure KillApp(Force: Boolean);
var
  R: Integer;
  Args: String;
begin
  // /T YOK: uygulama icinden baslatilan kurulum, uygulamanin alt surecidir; agaci oldurmek kurulumu da oldurur.
  Args := '/IM {#AppExe}';
  if Force then
    Args := '/F ' + Args;
  Exec(ExpandConstant('{sys}\taskkill.exe'), Args, '', SW_HIDE, ewWaitUntilTerminated, R);
  Log(Format('taskkill %s -> %d', [Args, R]));
end;

function CloseRunningApp(): Boolean;
begin
  Result := True;
  if not IsAppRunning() then
    exit;
  Log('Uygulama acik: kapanmasi bekleniyor');
  if WaitAppExit(8) then
    exit;
  KillApp(False);
  if WaitAppExit(20) then
  begin
    Log('Uygulama kapatma istegiyle kapandi');
    exit;
  end;
  if SuppressibleMsgBox(CustomMessage('ForceClose'), mbConfirmation, MB_YESNO, IDYES) = IDYES then
  begin
    KillApp(True);
    if WaitAppExit(10) then
    begin
      Log('Uygulama zorla kapatildi');
      exit;
    end;
  end;
  Result := False;
end;

// ------------------------------------------------------------------ eski surum temizligi
// Kullanici verisi (%APPDATA%\RobotHMI icindeki ayarlar, kalibrasyon, programlar, kayitlar) SILINMEZ.
// Silinenler: indirilmis eski guncellemeler, eski kurulum/exe kopyalari (Indirilenler), yarim kalmis
// guncelleme artiklari ve eski surumlerin %TEMP% icinde biraktigi acilmis kopyalar.
procedure DeleteMatching(const Dir, Pattern: String);
var
  FR: TFindRec;
  P: String;
begin
  if FindFirst(AddBackslash(Dir) + Pattern, FR) then
  try
    repeat
      if (FR.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0 then
      begin
        P := AddBackslash(Dir) + FR.Name;
        if CompareText(P, ExpandConstant('{srcexe}')) <> 0 then
          if DeleteFile(P) then
            Log('Silindi: ' + P)
          else
            Log('Silinemedi: ' + P);
      end;
    until not FindNext(FR);
  finally
    FindClose(FR);
  end;
end;

procedure DeleteOldExtractDirs();
var
  FR: TFindRec;
  Temp, D: String;
begin
  // PyInstaller tek dosya exe'si her acilista %TEMP%\_MEIxxxx klasorune acilir; zorla kapanan
  // ya da coken surumler bu klasoru birakir (~200 MB). Yalnizca icinde robot_hmi\assets olanlar bizimdir.
  Temp := ExpandConstant('{%TEMP}');
  if FindFirst(AddBackslash(Temp) + '_MEI*', FR) then
  try
    repeat
      if (FR.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
      begin
        D := AddBackslash(Temp) + FR.Name;
        // Klasor adini degistirmek, icinde acik dosya varsa basarisiz olur: kullanilan klasore dokunulmaz.
        if DirExists(D + '\robot_hmi\assets') then
          if RenameFile(D, D + '-sil') then
          begin
            if DelTree(D + '-sil', True, True, True) then
              Log('Silindi: ' + D)
            else
              Log('Silinemedi: ' + D);
          end
          else
            Log('Kullanimda, atlandi: ' + D);
      end;
    until not FindNext(FR);
  finally
    FindClose(FR);
  end;
end;

function DownloadsDir(): String;
begin
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders',
                             '{374DE290-123F-4565-9164-39C4925E467B}', Result) then
    Result := ExpandConstant('{%USERPROFILE}') + '\Downloads';
end;

// Uygulamanin indirdigi guncellemeler (bu kurulum oradan calisiyorsa kendisi atlanir).
// Uygulama KAPATILMADAN ONCE silinir: eski surumler (1.11.0 ve oncesi) kapanirken indirilmis
// paketi kendileri baslatiyordu; o paket daha eskiyse bu kurulumla ayni anda calisip surumu geri dusururdu.
procedure CleanDownloadedUpdates();
var
  Updates: String;
begin
  Updates := ExpandConstant('{userappdata}\RobotHMI\updates');
  if DirExists(Updates) then
    DeleteMatching(Updates, '*');
end;

procedure CleanOldVersions();
var
  Dl: String;
begin
  CleanDownloadedUpdates();     // uygulama kapanirken yeniden indirmis olabilir
  // 2) Kurulum klasorundeki eski artiklar (tasinabilir exe takasindan kalanlar)
  DeleteMatching(ExpandConstant('{app}'), '*.old');
  DeleteMatching(ExpandConstant('{app}'), '*.part');
  DeleteMatching(ExpandConstant('{app}'), 'robothmi_update.cmd');
  // 3) Indirilenler: eski kurulum paketleri ve tasinabilir exe kopyalari
  Dl := DownloadsDir();
  if DirExists(Dl) then
  begin
    DeleteMatching(Dl, 'RobotHMI-Setup-*.exe');
    DeleteMatching(Dl, 'RobotHMI.exe');
    DeleteMatching(Dl, 'RobotHMI (*).exe');
  end;
  // 4) Eski surumlerin %TEMP% icinde biraktigi acilmis kopyalar
  DeleteOldExtractDirs();
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  CleanDownloadedUpdates();
  if not CloseRunningApp() then
  begin
    Result := CustomMessage('StillRunning');
    exit;
  end;
  // Uygulama kapaliyken temizle: acik bir surumun klasorlerine dokunulmasin
  CleanOldVersions();
end;

function RelaunchRequested(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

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

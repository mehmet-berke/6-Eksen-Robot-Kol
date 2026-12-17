# Kurulum paketinin gerçek Windows denemesi (CI: test.yml > kurulum işi).
# 1) Eski sürüm artıkları silinir, kullanıcı ayarları kalır.
# 2) Uygulama AÇIKKEN, uygulamanın kendi "Güncelle" komutuyla üstüne kurulur:
#    "uygulamalar kapatılamadı" / "kod 5" olmadan biter ve uygulama yeniden açılır.
$ErrorActionPreference = 'Stop'
$setup = (Get-ChildItem "$PSScriptRoot\Output\RobotHMI-Setup-*.exe" | Select-Object -First 1).FullName
$app = Join-Path $env:LOCALAPPDATA 'Programs\RobotHMI\RobotHMI.exe'
$logs = Join-Path $PSScriptRoot 'Output'
$script:n = 0

# Start-Process -Wait, kurulumun yeniden açtığı uygulamayı da (alt süreç) bekler ve takılır;
# yalnız kurulum sürecini, süre sınırıyla bekle.
function Wait-Exit($p, [int]$sec, [string]$what) {
    if (-not $p.WaitForExit($sec * 1000)) {
        try { $p.Kill() } catch {}
        throw "BAŞARISIZ: $what $sec saniyede bitmedi"
    }
    $p.WaitForExit()
}

function Run-Setup([string[]]$extra) {
    $script:n++
    $log = Join-Path $logs "kurulum-$($script:n).log"
    Write-Host "--- kurulum $($script:n) başlıyor: $($extra -join ' ')"
    $p = Start-Process $setup -ArgumentList ($extra + @("/LOG=`"$log`"")) -PassThru
    $null = $p.Handle                                     # ExitCode okunabilsin
    try { Wait-Exit $p 300 "kurulum $($script:n)" }
    catch { if (Test-Path $log) { Get-Content $log | Write-Host }; throw }
    Write-Host "--- kurulum $($script:n) çıkış kodu $($p.ExitCode)"
    Get-Content $log | Select-String -Pattern 'Uygulama|taskkill|Silindi|Silinemedi|atlandi|DeleteFile|failed|Hata' | ForEach-Object { Write-Host $_ }
    return @{ Code = $p.ExitCode; Log = (Get-Content $log -Raw) }
}
function App-Count { @(Get-Process -Name RobotHMI -ErrorAction SilentlyContinue).Count }
function Must($cond, $msg) { if (-not $cond) { throw "BAŞARISIZ: $msg" } ; Write-Host "tamam: $msg" }

# --- eski sürüm artıkları ve korunması gereken kullanıcı verisi
$data = Join-Path $env:APPDATA 'RobotHMI'
New-Item -ItemType Directory -Force "$data\updates" | Out-Null
Set-Content "$data\updates\RobotHMI-Setup-1.0.0.1.exe" 'eski'
Set-Content "$data\updates\RobotHMI-Setup-1.0.0.2.exe.part" 'yarim'
Set-Content "$data\ayar-deneme.json" '{"l3": 333.5}'
$dl = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders' -ErrorAction SilentlyContinue).'{374DE290-123F-4565-9164-39C4925E467B}'
if (-not $dl) { $dl = Join-Path $env:USERPROFILE 'Downloads' }
New-Item -ItemType Directory -Force $dl | Out-Null
Set-Content "$dl\RobotHMI-Setup-1.9.0.12.exe" 'eski'
Set-Content "$dl\RobotHMI (1).exe" 'eski'
Set-Content "$dl\baska-dosya.txt" 'kalmali'
New-Item -ItemType Directory -Force "$env:TEMP\_MEIdeneme1\robot_hmi\assets" | Out-Null
Set-Content "$env:TEMP\_MEIdeneme1\robot_hmi\assets\x" 'eski'
New-Item -ItemType Directory -Force "$env:TEMP\_MEIbaska" | Out-Null
Set-Content "$env:TEMP\_MEIbaska\x" 'baska uygulama'

$r = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
Must ($r.Code -eq 0) 'ilk kurulum'
Must (Test-Path $app) 'exe kuruldu'
Must (-not (Test-Path "$data\updates\RobotHMI-Setup-1.0.0.1.exe")) 'indirilmiş eski güncelleme silindi'
Must (-not (Test-Path "$data\updates\RobotHMI-Setup-1.0.0.2.exe.part")) 'yarım indirme silindi'
Must (Test-Path "$data\ayar-deneme.json") 'kullanıcı ayarı kaldı'
Must (-not (Test-Path "$dl\RobotHMI-Setup-1.9.0.12.exe")) 'Indirilenler: eski kurulum paketi silindi'
Must (-not (Test-Path "$dl\RobotHMI (1).exe")) 'Indirilenler: eski exe kopyası silindi'
Must (Test-Path "$dl\baska-dosya.txt") 'Indirilenler: başka dosya kaldı'
Must (-not (Test-Path "$env:TEMP\_MEIdeneme1")) 'eski açılmış kopya (%TEMP%) silindi'
Must (Test-Path "$env:TEMP\_MEIbaska\x") 'başka uygulamanın %TEMP% klasörü kaldı'

# --- uygulama açıkken güncelle
Write-Host '--- uygulama açılıyor'
Start-Process $app -ArgumentList '--mock'
for ($i = 0; $i -lt 60 -and (App-Count) -lt 1; $i++) { Start-Sleep 1 }
Start-Sleep 15                                            # arayüz tam açılsın
Must ((App-Count) -ge 1) "uygulama açık ($(App-Count) süreç)"
$old = Get-Process -Name RobotHMI | Select-Object -ExpandProperty Id

# Uygulamanın "Güncelle" düğmesinin verdiği bayraklar (robot_hmi/updater.py > install_setup)
$r = Run-Setup @('/SILENT', '/SUPPRESSMSGBOXES', '/NOCLOSEAPPLICATIONS', '/NOCANCEL', '/NORESTART', '/RELAUNCH=1')
Must ($r.Code -eq 0) 'uygulama açıkken kurulum hatasız bitti'
Must ($r.Log -notmatch 'DeleteFile failed|code 5|kod 5') 'dosya kilidi (kod 5) yok'
Must ($r.Log -match 'Uygulama (kapatma istegiyle kapandi|zorla kapatildi)') 'kurulum uygulamayı kapattı'
for ($i = 0; $i -lt 60 -and (App-Count) -lt 1; $i++) { Start-Sleep 1 }
$new = @(Get-Process -Name RobotHMI -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
Must ($new.Count -ge 1) 'uygulama yeniden açıldı'
Must (-not ($new | Where-Object { $old -contains $_ })) 'açık olan eski süreç kalmadı'

# --- eski sürümün (1.10.x / 1.11.0) "Güncelle" bayraklarıyla: /CLOSEAPPLICATIONS Restart Manager'ı açar,
#     yine de kurulum uygulamayı kendisi kapatıp hatasız bitmeli
$old = @(Get-Process -Name RobotHMI -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
Must ($old.Count -ge 1) 'uygulama hâlâ açık (eski sürüm denemesi)'
$r = Run-Setup @('/SILENT', '/SUPPRESSMSGBOXES', '/CLOSEAPPLICATIONS', '/RESTARTAPPLICATIONS', '/NOCANCEL', '/NORESTART')
Must ($r.Code -eq 0) 'eski sürümün bayraklarıyla kurulum hatasız bitti'
Must ($r.Log -notmatch 'DeleteFile failed|code 5|kod 5') 'eski sürüm bayraklarıyla dosya kilidi (kod 5) yok'
Must (-not (Get-Process -Name RobotHMI -ErrorAction SilentlyContinue | Where-Object { $old -contains $_.Id })) 'eski süreç kapatıldı'

# --- toparla
Stop-Process -Name RobotHMI -Force -ErrorAction SilentlyContinue
Start-Sleep 3
$un = Join-Path $env:LOCALAPPDATA 'Programs\RobotHMI\unins000.exe'
if (Test-Path $un) {
    $p = Start-Process $un -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES' -PassThru
    Wait-Exit $p 120 'kaldırma'
}
Write-Host 'Kurulum denemesi geçti.'

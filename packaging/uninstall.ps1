<#
.SYNOPSIS
    解除安裝 Novahusk 星骸。

.DESCRIPTION
    把 install.ps1 做過的事逐一還原：程式檔案、捷徑、檔案關聯、
    解除安裝登錄項目。

    使用者的設定與音樂庫快取存在 %APPDATA%\Novahusk，預設會保留 ——
    重新安裝時播放清單與偏好都還在。要一併清掉請加 -Purge。

.PARAMETER Purge
    連同 %APPDATA%\Novahusk 的設定與快取一起刪除。改名前留在 %APPDATA%\Aurora 的
    那一份也會刪 —— 否則重新安裝時，舊的播放清單會再被接回來。
#>

[CmdletBinding()]
param([switch]$Purge)

$ErrorActionPreference = 'Stop'

$AppName      = 'Novahusk'
$DisplayName  = 'Novahusk 星骸'
$InstallDir   = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppName"
$UserData     = Join-Path $env:APPDATA 'Novahusk'

function Write-Step([string]$Message) { Write-Host "  $Message" -ForegroundColor Cyan }

Write-Host ""
Write-Host "解除安裝 $DisplayName" -ForegroundColor White
Write-Host ("=" * 46)

# 只處理這份安裝來源的行程，不影響另一處便攜版 Novahusk。
$exe = Join-Path $InstallDir 'Novahusk.exe'
$running = @(Get-Process -Name 'Novahusk' -ErrorAction SilentlyContinue | Where-Object {
    try { [string]::Equals($_.Path, $exe, [StringComparison]::OrdinalIgnoreCase) }
    catch { $false }
})
if ($running) {
    Write-Step "等待執行中的 Novahusk 結束…"
    foreach ($process in $running) {
        [void]$process.CloseMainWindow()
        [void]$process.WaitForExit(4000)
        if (-not $process.HasExited) {
            Write-Host '程式仍在執行。請先自行關閉 Novahusk，再解除安裝。' -ForegroundColor Red
            exit 1
        }
    }
}

# --- 檔案關聯 -------------------------------------------------------------
# 先移除關聯再刪檔案，否則執行檔沒了就叫不動 --register-file-types 的反向操作。

if (Test-Path -LiteralPath $exe) {
    $removed = Start-Process -FilePath $exe -ArgumentList '--unregister-file-types' `
        -Wait -PassThru
    if ($removed.ExitCode -ne 0) {
        Write-Host '取消檔案關聯失敗，解除安裝已停止，請先處理此問題。' -ForegroundColor Red
        exit 1
    }
    Write-Step "已移除檔案關聯"
}

# 保險：直接清掉可能殘留的登錄項目
foreach ($ext in '.mp3', '.flac', '.wav', '.ogg', '.oga') {
    $key = "HKCU:\Software\Classes\$ext\OpenWithProgids"
    if (Test-Path $key) {
        Remove-ItemProperty -Path $key -Name 'Novahusk.AudioFile' -ErrorAction SilentlyContinue
    }
}
foreach ($key in @(
    'HKCU:\Software\Classes\Novahusk.AudioFile',
    'HKCU:\Software\Classes\Applications\Novahusk.exe',
    'HKCU:\Software\Novahusk'
)) {
    if (Test-Path $key) { Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue }
}
# 改名前的項目如果已由這份安裝接手，也要收掉；指向別的執行檔就不是我們的。
foreach ($key in 'HKCU:\Software\Classes\AURORA.AudioFile',
                 'HKCU:\Software\Classes\Applications\AURORA.exe') {
    $command = (Get-ItemProperty -Path "$key\shell\open\command" `
        -ErrorAction SilentlyContinue).'(default)'
    if ("$command".IndexOf($exe, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
        Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue
    }
}
Remove-ItemProperty -Path 'HKCU:\Software\RegisteredApplications' -Name 'Novahusk' `
    -ErrorAction SilentlyContinue

# --- 捷徑 -----------------------------------------------------------------

$links = @(
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$DisplayName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Desktop')) "$DisplayName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk")
)
foreach ($link in $links) {
    if (Test-Path -LiteralPath $link) {
        Remove-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
        Write-Step "已移除捷徑 $(Split-Path $link -Leaf)"
    }
}

# --- 程式檔案 -------------------------------------------------------------

if (Test-Path -LiteralPath $InstallDir) {
    # powershell 在執行前已將 .ps1 載入，無須啟動不可觀測的背景刪除行程。
    # 若被防毒軟體或其他程式占用，必須報錯而非印「解除安裝完成」。
    try {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force
    } catch {
        Write-Host "程式檔案仍無法移除：$($_.Exception.Message)" -ForegroundColor Red
        Write-Host "請關閉程式及佔用中的檔案，再重新執行解除安裝。" -ForegroundColor Yellow
        exit 1
    }
    Write-Step "已移除程式檔案"
}

# --- 登錄項目 -------------------------------------------------------------

if (Test-Path $UninstallKey) {
    Remove-Item -Path $UninstallKey -Recurse -Force -ErrorAction SilentlyContinue
    Write-Step "已移除解除安裝登錄項目"
}

# --- 使用者資料 -----------------------------------------------------------

if ($Purge) {
    if (Test-Path -LiteralPath $UserData) {
        Remove-Item -LiteralPath $UserData -Recurse -Force
        Write-Step "已刪除設定與音樂庫快取"
    }
    # Aurora 可能是別的程式的資料夾：先認出是我們的設定檔，而且只刪自己建的東西。
    $legacyData = Join-Path $env:APPDATA 'Aurora'
    $legacyConfig = Join-Path $legacyData 'config.json'
    if (Test-Path -LiteralPath $legacyConfig) {
        try {
            $old = Get-Content -LiteralPath $legacyConfig -Raw -Encoding UTF8 | ConvertFrom-Json
            $names = @($old.PSObject.Properties.Name)
        } catch { $names = @() }
        if ($names -contains 'playlist' -and $names -contains 'library_folders' -and
            $names -contains 'quality_preset') {
            foreach ($item in 'config.json', 'library.json', 'hrtf.npz', 'hrtf', 'covers') {
                $path = Join-Path $legacyData $item
                if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
            }
            if (-not (Get-ChildItem -LiteralPath $legacyData -Force)) {
                Remove-Item -LiteralPath $legacyData -Force
            }
            Write-Step "已刪除改名前的設定與快取"
        }
    }
} elseif (Test-Path -LiteralPath $UserData) {
    Write-Step "設定與播放清單保留在 $UserData（要清除請加 -Purge）"
}

Write-Host ""
Write-Host "解除安裝完成。" -ForegroundColor Green
Write-Host ""

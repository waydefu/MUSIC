<#
.SYNOPSIS
    安裝 Novahusk 星骸（單一使用者，不需要系統管理員權限）。

.DESCRIPTION
    做五件事：

      1. 把整個程式資料夾複製到 %LOCALAPPDATA%\Programs\Novahusk
      2. 建立開始功能表與桌面捷徑
      3. 註冊音訊檔的「開啟方式」，讓 Novahusk 出現在右鍵選單裡
      4. 寫入解除安裝資訊，讓它出現在「設定 → 應用程式」清單中
      5. 前四件都成功之後，才移除改名前的 AURORA 極光播放器（有裝的話）。
         舊的設定與播放清單留在原處，新版第一次啟動時會自己複製過來

    全程只寫入 HKCU 與使用者自己的資料夾，不碰系統目錄，
    所以不需要提權，解除安裝也能還原得乾淨。

.PARAMETER NoShortcut
    不要建立桌面捷徑。

.PARAMETER NoAssociate
    不要註冊檔案關聯。

.PARAMETER NoLaunch
    安裝完不要詢問是否啟動，直接結束。自動化安裝時使用。

.NOTES
    這個檔案必須存成「UTF-8 with BOM」。Windows PowerShell 5.1 沒有 BOM
    就會用系統 ANSI 代碼頁解讀（繁中版是 cp950），中文註解與字串會變成亂碼
    並讓解析器直接失敗。tools/make_release.py 會檢查 BOM 是否存在。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install.ps1
#>

[CmdletBinding()]
param(
    [switch]$NoShortcut,
    [switch]$NoAssociate,
    [switch]$NoLaunch
)

$ErrorActionPreference = 'Stop'

$AppName      = 'Novahusk'
$DisplayName  = 'Novahusk 星骸'
$Publisher    = 'waydefu'
$SourceDir    = Join-Path $PSScriptRoot 'Novahusk'
$InstallRoot  = Join-Path $env:LOCALAPPDATA 'Programs'
$InstallDir   = Join-Path $InstallRoot $AppName
$ExePath      = Join-Path $InstallDir 'Novahusk.exe'
$UninstallRoot = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
$UninstallKey = "$UninstallRoot\$AppName"

# 改名前的安裝。Aurora 這個名字很多程式在用，所以不能只看資料夾名稱，
# 要連只有我們才有的內部檔案都在，才認定是自己的舊版。
$LegacyDisplayName  = 'AURORA 極光播放器'
$LegacyDir          = Join-Path $InstallRoot 'AURORA'
$LegacyExe          = Join-Path $LegacyDir 'AURORA.exe'
$LegacyUninstallKey = "$UninstallRoot\AURORA"
$hadLegacy = (Test-Path -LiteralPath $LegacyExe) -and
    (Test-Path -LiteralPath (Join-Path $LegacyDir '_internal\aurora\qml\Main.qml'))

function Write-Step([string]$Message) {
    Write-Host "  $Message" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "安裝 $DisplayName" -ForegroundColor White
Write-Host ("=" * 46)

# --- 前置檢查 -------------------------------------------------------------

if (-not (Test-Path -LiteralPath $SourceDir)) {
    Write-Host "找不到程式檔案：$SourceDir" -ForegroundColor Red
    Write-Host "請先把下載的 ZIP 完整解壓縮，再從解壓後的資料夾執行這個腳本。" -ForegroundColor Red
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $SourceDir 'Novahusk.exe'))) {
    Write-Host "找不到 Novahusk.exe，壓縮檔可能不完整。" -ForegroundColor Red
    exit 1
}

# 先在同一磁碟 staging 並驗證；不要一開始就刪掉仍可用的舊版本。
# 這讓複製中斷／磁碟不足都能保留原本的安裝。
New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
$nonce = [guid]::NewGuid().ToString('N')
$stageDir = Join-Path $InstallRoot "Novahusk-stage-$nonce"
$backupDir = Join-Path $InstallRoot "Novahusk-backup-$nonce"
$hadOld = Test-Path -LiteralPath $InstallDir
$shortcutBackups = @{}
$newShortcuts = New-Object 'System.Collections.Generic.List[string]'
$uninstallKeyPreviouslyExisted = Test-Path $UninstallKey
$previousUninstall = if ($uninstallKeyPreviouslyExisted) {
    Get-ItemProperty -Path $UninstallKey
} else { $null }
$associationAttempted = $false

try {
    Write-Step "預先複製新版程式檔案…"
    Copy-Item -LiteralPath $SourceDir -Destination $stageDir -Recurse -Force
    if (-not (Test-Path -LiteralPath (Join-Path $stageDir 'Novahusk.exe')) -or
        -not (Test-Path -LiteralPath (Join-Path $stageDir '_internal'))) {
        throw '新版程式檔案缺少必要內容，原有安裝未動。'
    }

    # 只處理此安裝目錄（與改名前安裝目錄）的行程，不能對所有同名行程強制結束。
    # 舊版也要先關：它結束時才會把最後的播放清單存檔，新版要接的就是那一份。
    $targets = @($ExePath)
    if ($hadLegacy) { $targets += $LegacyExe }
    $running = @(Get-Process -Name 'Novahusk', 'AURORA' -ErrorAction SilentlyContinue | Where-Object {
        try { $targets -contains $_.Path }
        catch { $false }
    })
    foreach ($process in $running) {
        [void]$process.CloseMainWindow()
        [void]$process.WaitForExit(4000)
        if (-not $process.HasExited) {
            throw "$($process.ProcessName) 還在執行。請先關閉程式並保存資料，再重新安裝。"
        }
    }

    if ($hadOld) { Move-Item -LiteralPath $InstallDir -Destination $backupDir }
    Move-Item -LiteralPath $stageDir -Destination $InstallDir
    Write-Step "已將已驗證的新版程式檔案切換至 $InstallDir"

$sizeMb = [math]::Round(
    (Get-ChildItem $InstallDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB)
Write-Step "已安裝 $sizeMb MB"

# --- 捷徑 -----------------------------------------------------------------

$shell = New-Object -ComObject WScript.Shell

function New-AppShortcut {
    <#
        WScript.Shell 的 COM 介面會把路徑經 ANSI 代碼頁轉換，含中文的
        檔名會變成「Novahusk ?????.lnk」並以 FileNotFoundException 失敗。
        （實測：ASCII 檔名可以，中文檔名 100% 失敗。）

        所以先用純 ASCII 的暫存檔名建立捷徑，再用 .NET 的檔案 API 改名 ——
        那條路徑是完整 Unicode，不經過代碼頁轉換。
    #>
    param([string]$Directory, [string]$FileName, [string]$Description = '')

    if (-not (Test-Path -LiteralPath $Directory)) {
        New-Item -ItemType Directory -Path $Directory -Force | Out-Null
    }

    $temp = Join-Path $Directory ('novahusk-shortcut-' + [guid]::NewGuid().ToString('N') + '.lnk')
    $link = $shell.CreateShortcut($temp)
    $link.TargetPath       = $ExePath
    $link.WorkingDirectory = $InstallDir
    $link.IconLocation     = "$ExePath,0"
    if ($Description) { $link.Description = $Description }
    $link.Save()

    $final = Join-Path $Directory $FileName
    try {
        if (Test-Path -LiteralPath $final) {
            $backupName = 'Novahusk-link-{0}-{1}.lnk' -f $nonce, $shortcutBackups.Count
            $shortcutBackup = Join-Path $InstallRoot $backupName
            Copy-Item -LiteralPath $final -Destination $shortcutBackup -Force
            $shortcutBackups[$final] = $shortcutBackup
        } else {
            [void]$newShortcuts.Add($final)
        }
        Move-Item -LiteralPath $temp -Destination $final -Force
    } finally {
        if (Test-Path -LiteralPath $temp) {
            Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
        }
    }
    return (Test-Path -LiteralPath $final)
}

# 用 API 取資料夾位置而不是硬寫路徑：企業環境會把它們重新導向
$startMenu = [Environment]::GetFolderPath('Programs')
if (New-AppShortcut $startMenu "$DisplayName.lnk" '封面沉浸式桌面音樂播放器') {
    Write-Step "已建立開始功能表捷徑"
} else {
    Write-Host "  開始功能表捷徑建立失敗（不影響使用）" -ForegroundColor Yellow
}

if (-not $NoShortcut) {
    # OneDrive 會接管桌面，一定要用系統回報的實際位置
    $desktop = [Environment]::GetFolderPath('Desktop')
    if (New-AppShortcut $desktop "$DisplayName.lnk") {
        Write-Step "已建立桌面捷徑"
    } else {
        Write-Host "  桌面捷徑建立失敗（不影響使用）" -ForegroundColor Yellow
    }
}

# --- 解除安裝資訊 ---------------------------------------------------------

$version = '0.3.0'
New-Item -Path $UninstallKey -Force | Out-Null
Set-ItemProperty -Path $UninstallKey -Name 'DisplayName'     -Value $DisplayName
Set-ItemProperty -Path $UninstallKey -Name 'DisplayVersion'  -Value $version
Set-ItemProperty -Path $UninstallKey -Name 'Publisher'       -Value $Publisher
Set-ItemProperty -Path $UninstallKey -Name 'DisplayIcon'     -Value $ExePath
Set-ItemProperty -Path $UninstallKey -Name 'InstallLocation' -Value $InstallDir
Set-ItemProperty -Path $UninstallKey -Name 'NoModify'        -Value 1 -Type DWord
Set-ItemProperty -Path $UninstallKey -Name 'NoRepair'        -Value 1 -Type DWord
Set-ItemProperty -Path $UninstallKey -Name 'EstimatedSize'   -Value ($sizeMb * 1024) -Type DWord
Set-ItemProperty -Path $UninstallKey -Name 'UninstallString' `
    -Value ('powershell -ExecutionPolicy Bypass -File "' +
            (Join-Path $InstallDir 'uninstall.ps1') + '"')

Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'uninstall.ps1') `
          -Destination $InstallDir -Force
Write-Step "已登錄解除安裝資訊"

    # 註冊最晚執行，最小化 OS-side 副作用可能被後續步驟否決的視窗。
    if (-not $NoAssociate) {
        # GUI subsystem executables do not reliably block a naked PowerShell `&`.
        $associationAttempted = $true
        $registered = Start-Process -FilePath $ExePath `
            -ArgumentList '--register-file-types' -Wait -PassThru
        if ($registered.ExitCode -ne 0) {
            throw "檔案關聯註冊失敗（exit $($registered.ExitCode)）"
        }
        Write-Step "已註冊檔案關聯（MP3 / FLAC / WAV / OGG）"
    }

    # 所有必要步驟完成，才可丟棄原版本；設定始終位於獨立 APPDATA。
    # 已確認安裝成功。舊版備份的清理屬於非必要 housekeeping，清理失敗
    # 不能反過來觸發 rollback（備份可能已刪到一半）。
    if (Test-Path -LiteralPath $backupDir) {
        Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $backupDir) {
            Write-Host "備份目錄清理未完成：$backupDir（可在關閉程式後刪除）" -ForegroundColor Yellow
        }
    }
    foreach ($shortcutBackup in $shortcutBackups.Values) {
        Remove-Item -LiteralPath $shortcutBackup -Force -ErrorAction SilentlyContinue
    }
} catch {
    Write-Host "安裝失敗：$($_.Exception.Message)" -ForegroundColor Red
    if ($associationAttempted -and -not $hadOld -and (Test-Path -LiteralPath $ExePath)) {
        # 首次安裝的部分 HKCU 註冊不可留下指向不存在 exe 的項目。
        # 升級安裝的原有關聯指向同一安裝路徑，不應盲目解除註冊。
        try {
            $unregistered = Start-Process -FilePath $ExePath `
                -ArgumentList '--unregister-file-types' -Wait -PassThru
            if ($unregistered.ExitCode -ne 0) {
                Write-Host '請確認檔案關聯已清除（解除註冊回傳非零）。' -ForegroundColor Yellow
            }
        } catch {
            Write-Host '檔案關聯回滾失敗，請手動移除 Novahusk 的「開啟方式」。' -ForegroundColor Yellow
        }
    }
    foreach ($link in $newShortcuts) {
        Remove-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
    }
    foreach ($link in $shortcutBackups.Keys) {
        try { Copy-Item -LiteralPath $shortcutBackups[$link] -Destination $link -Force }
        catch { Write-Host "捷徑回滾失敗：$link" -ForegroundColor Yellow }
    }
    if ($uninstallKeyPreviouslyExisted) {
        try {
            New-Item -Path $UninstallKey -Force | Out-Null
            $oldNames = @($previousUninstall.PSObject.Properties | Where-Object {
                $_.Name -notmatch '^PS(Path|ParentPath|ChildName|Drive|Provider)$'
            } | ForEach-Object { $_.Name })
            foreach ($item in (Get-ItemProperty $UninstallKey).PSObject.Properties) {
                if ($item.Name -notmatch '^PS' -and $item.Name -notin $oldNames) {
                    Remove-ItemProperty -Path $UninstallKey -Name $item.Name
                }
            }
            foreach ($name in $oldNames) {
                Set-ItemProperty -Path $UninstallKey -Name $name -Value $previousUninstall.$name
            }
        } catch {
            Write-Host '解除安裝登錄項目無法完整回滾，請檢查 Windows 設定。' -ForegroundColor Yellow
        }
    } elseif (Test-Path $UninstallKey) {
        Remove-Item -Path $UninstallKey -Recurse -Force -ErrorAction SilentlyContinue
    }
    # Move 失敗或後續註冊失敗時復原舊程式。不能留下半安裝版本。
    if (Test-Path -LiteralPath $backupDir) {
        if (Test-Path -LiteralPath $InstallDir) {
            Remove-Item -LiteralPath $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        Move-Item -LiteralPath $backupDir -Destination $InstallDir
        Write-Host '舊版程式已復原。' -ForegroundColor Yellow
    } elseif (-not $hadOld -and (Test-Path -LiteralPath $InstallDir)) {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    exit 1
} finally {
    if (Test-Path -LiteralPath $stageDir) {
        Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    foreach ($shortcutBackup in $shortcutBackups.Values) {
        Remove-Item -LiteralPath $shortcutBackup -Force -ErrorAction SilentlyContinue
    }
}

# --- 移除改名前的版本 -----------------------------------------------------
# 走到這裡代表新版已經完整裝好。以下全部是盡力而為的收尾：任何一步失敗都只
# 提醒，不能回頭把裝好的新版拆掉。使用者資料（%APPDATA%\Aurora）一律不動。

if ($hadLegacy) {
    Write-Step "移除改名前的 $LegacyDisplayName…"
    if ($NoAssociate) {
        # 沒有要註冊新版，所以請舊版自己取消，否則會留下指向不存在執行檔的項目。
        try {
            Start-Process -FilePath $LegacyExe -ArgumentList '--unregister-file-types' -Wait
        } catch {
            Write-Host "  舊版的檔案關聯無法取消：$($_.Exception.Message)" -ForegroundColor Yellow
        }
        # 使用者手動挑過執行檔時檔案總管自己建的項目，舊版的取消功能不會處理它。
        $picked = 'HKCU:\Software\Classes\Applications\AURORA.exe'
        $command = (Get-ItemProperty -Path "$picked\shell\open\command" `
            -ErrorAction SilentlyContinue).'(default)'
        if ("$command".IndexOf($LegacyExe, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
            Remove-Item -Path $picked -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    foreach ($folder in 'Programs', 'Desktop') {
        $link = Join-Path ([Environment]::GetFolderPath($folder)) "$LegacyDisplayName.lnk"
        Remove-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $LegacyDir -Recurse -Force -ErrorAction SilentlyContinue
    # 舊的解除安裝程式沒了，Windows 設定裡的那一項就只剩點了沒反應的空殼，
    # 所以即使還有個別檔案被佔用而刪不掉，也要一併移除。
    if (-not (Test-Path -LiteralPath (Join-Path $LegacyDir 'uninstall.ps1'))) {
        $legacyEntry = Get-ItemProperty -Path $LegacyUninstallKey -ErrorAction SilentlyContinue
        if ($legacyEntry -and $legacyEntry.InstallLocation -eq $LegacyDir) {
            Remove-Item -Path $LegacyUninstallKey -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    if (Test-Path -LiteralPath $LegacyDir) {
        Write-Host "  舊版檔案未完全移除：$LegacyDir（可稍後手動刪除）" -ForegroundColor Yellow
    } else {
        Write-Step "已移除舊版；設定與播放清單會在第一次啟動時接過來"
    }
    if (-not $NoAssociate) {
        # 舊執行檔不在了，新版這時才會接手舊的關聯（見 fileassoc.py）：原本把
        # 舊版設成預設播放器的人，雙擊音樂檔照樣會開。
        try {
            Start-Process -FilePath $ExePath -ArgumentList '--register-file-types' -Wait
        } catch {
            Write-Host "  舊的預設播放器選擇未能接手，請重新選一次。" -ForegroundColor Yellow
        }
    }
}

# --- 完成 -----------------------------------------------------------------

Write-Host ""
Write-Host "安裝完成。" -ForegroundColor Green
Write-Host "  程式位置：$InstallDir"
Write-Host ""
Write-Host "要讓音樂檔預設用 Novahusk 開啟：" -ForegroundColor Yellow
Write-Host "  在音樂檔上按右鍵 →「開啟方式」→「選擇其他應用程式」"
Write-Host "  → 選 $DisplayName → 按「一律」"
Write-Host ""
Write-Host "  （Windows 10 之後不允許程式自行設定預設播放器，"
Write-Host "    這一步必須由你確認，任何程式都繞不過去。）" -ForegroundColor DarkGray
Write-Host ""

if (-not $NoLaunch) {
    $answer = Read-Host "現在啟動 Novahusk 嗎？(Y/n)"
    if ($answer -eq '' -or $answer -match '^[Yy]') {
        Start-Process -FilePath $ExePath
    }
}

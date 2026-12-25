# winfo installer: installs or updates winfo for the current Windows user. No admin rights needed.
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# Keep it beside the wheel (winfo-*.whl), or name the wheel with -Wheel. Run it again with a newer wheel to update.
param(
    [string]$Wheel,          # the wheel to install; otherwise the newest one beside this script, or in ..\dist
    [switch]$StartAtLogin,   # also start winfo when you sign in; without this nothing about that is changed
    [switch]$NoStart,        # don't start winfo afterwards
    [switch]$Uninstall       # remove winfo and its shortcuts; settings are kept
)

# No global $ErrorActionPreference = 'Stop': in Windows PowerShell 5.1 it turns any stderr line from a native program
# (uv prints progress there) into a fatal error. Exit codes are checked instead.

$Programs = [Environment]::GetFolderPath('Programs')
$Startup = [Environment]::GetFolderPath('Startup')

function Find-Uv {
    # winfo needs uv 0.9 or newer. An older one is left as it is and only used to run a newer one.
    $found = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $found) { return $null }
    if ("$(& uv --version)" -match '(\d+)\.(\d+)' -and ([int]$Matches[1] -gt 0 -or [int]$Matches[2] -ge 9)) {
        return @('uv')
    }
    return @('uv', 'tool', 'run', 'uv@latest')
}

function Invoke-Uv {
    $rest = @($script:Uv | Select-Object -Skip 1) + $args
    & $script:Uv[0] @rest
}

function Get-WinfoProcess {
    # Only what runs from the installed winfo, not one started from a source folder.
    $folder = "$script:Installed\"
    Get-Process winfo, pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and ($_.Path.StartsWith($folder, 'OrdinalIgnoreCase') -or $_.Path -eq $script:Command) }
}

function Close-Winfo {
    if (-not (Get-WinfoProcess)) { return }
    Write-Host 'Closing the running winfo'
    # Asked to quit it saves its settings and gives back reserved screen space.
    if (Test-Path $script:Program) { Start-Process $script:Program '--quit' -Wait }
    for ($i = 0; $i -lt 50 -and (Get-WinfoProcess); $i++) { Start-Sleep -Milliseconds 200 }
    Get-WinfoProcess | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

function New-WinfoShortcut([string]$Folder) {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $Folder 'winfo.lnk'))
    $link.TargetPath = $script:Program
    $link.WorkingDirectory = Split-Path $script:Program
    $link.IconLocation = Join-Path $script:Installed 'Lib\site-packages\winfo\winfo.ico'
    $link.Description = 'Desktop gadget strip'
    $link.Save()
}

# 1. The wheel
if (-not $Uninstall) {
    if (-not $Wheel) {
        $Wheel = Get-ChildItem $PSScriptRoot, (Join-Path $PSScriptRoot '..\dist') -Filter 'winfo-*.whl' -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
    }
    if (-not $Wheel -or -not (Test-Path -LiteralPath $Wheel -PathType Leaf)) {
        Write-Host 'No winfo wheel found. Put winfo-*.whl beside this script, or name it with -Wheel.'
        exit 1
    }
    $Wheel = (Resolve-Path -LiteralPath $Wheel).ProviderPath
}

# 2. uv, which brings its own Python 3.14 if the PC has none
$Uv = @(Find-Uv)
if (-not $Uv -and -not $Uninstall) {
    Write-Host 'uv was not found; installing it from https://astral.sh/uv'
    Invoke-RestMethod https://astral.sh/uv/install.ps1 -ErrorAction Stop | Invoke-Expression
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    $Uv = @(Find-Uv)
}
if (-not $Uv) {
    Write-Host 'uv could not be found. If it was just installed, open a new terminal and run this again.'
    exit 1
}
$Tools = "$(Invoke-Uv tool dir)".Trim()
$Bin = "$(Invoke-Uv tool dir --bin)".Trim()
if (-not $Tools -or -not $Bin) {
    Write-Host 'uv did not say where it keeps its tools.'
    exit 1
}
$Installed = Join-Path $Tools 'winfo'
$Program = Join-Path $Installed 'Scripts\winfo.exe'
$Command = Join-Path $Bin 'winfo.exe'

# 3. A running winfo keeps its files locked
Close-Winfo

if ($Uninstall) {
    Remove-Item (Join-Path $Programs 'winfo.lnk'), (Join-Path $Startup 'winfo.lnk') -ErrorAction SilentlyContinue
    Invoke-Uv tool uninstall winfo
    if ($LASTEXITCODE -ne 0) { exit 1 }
    Write-Host "winfo is removed. Your settings are still in $env:LOCALAPPDATA\winfo"
    exit 0
}

# 4. Install or update
Write-Host "Installing $(Split-Path $Wheel -Leaf)"
Invoke-Uv tool install --force --reinstall-package winfo --python 3.14 $Wheel
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Program)) {
    Write-Host 'Installing failed; see the messages above.'
    exit 1
}

# 5. Shortcuts: always in the Start menu, at login only if asked for
New-WinfoShortcut $Programs
if ($StartAtLogin) { New-WinfoShortcut $Startup }

# 6. Start it
if (-not $NoStart) { Start-Process $Program }
Write-Host 'Done. winfo is in the Start menu, and while it runs in the tray.'
if (-not $StartAtLogin) { Write-Host 'To start it when you sign in, turn on "Start at login" in its tray menu.' }

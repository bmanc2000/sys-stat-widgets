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

function Test-UvFolder([string]$Folder) {
    # A name that was decoded wrongly names a folder that is not there: the last part with letters beyond ASCII,
    # such as the user's own folder, has to exist.
    if ($Folder -notmatch '^([A-Za-z]:\\|\\\\)' -or $Folder -match '[?*<>|"]' -or $Folder.Contains([string][char]0xFFFD)) {
        return $false
    }
    while ($Folder -and [IO.Path]::GetFileName($Folder) -notmatch '[^\x00-\x7F]') {
        $Folder = [IO.Path]::GetDirectoryName($Folder)
    }
    return -not $Folder -or (Test-Path -LiteralPath $Folder)
}

function Get-UvFolders {
    # uv writes UTF-8; Windows PowerShell reads it in the console's code page, which spoils many user names.
    $before = $null
    try {
        $before = [Console]::OutputEncoding
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    } catch {
        $before = $null  # no console; the check on the folders catches a spoilt name
    }
    try {
        "$(Invoke-Uv tool dir)".Trim()
        "$(Invoke-Uv tool dir --bin)".Trim()
    } finally {
        if ($before) { try { [Console]::OutputEncoding = $before } catch {} }
    }
}

function Get-WinfoProcess {
    # Only what runs from the installed winfo, not one started from a source folder.
    $folder = "$script:Installed\"
    Get-Process winfo, pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and ($_.Path.StartsWith($folder, 'OrdinalIgnoreCase') -or $_.Path -eq $script:Command) }
}

function Get-UnknownWinfo {
    # A winfo started as administrator hides its path, so it can't be told whether it uses these files.
    $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
    Get-Process winfo -ErrorAction SilentlyContinue | Where-Object { -not $_.Path -and $_.SessionId -eq $session }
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
    # The installed winfo makes it: WScript.Shell can't do names outside the PC's code page. Returns whether it did.
    try {
        $made = Start-Process -FilePath $script:Program -ArgumentList '--make-shortcut', "`"$Folder`"" -Wait -PassThru -ErrorAction Stop
    } catch {
        Write-Host $_
        return $false
    }
    return $made.ExitCode -eq 0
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

# Uninstalling removes the shortcuts first, which needs neither uv nor the program
if ($Uninstall) {
    Remove-Item -LiteralPath (Join-Path $Programs 'winfo.lnk'), (Join-Path $Startup 'winfo.lnk') -ErrorAction SilentlyContinue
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
    if ($Uninstall) {
        Write-Host 'The shortcuts are removed, but uv was not found, so the program itself is still installed.'
    } else {
        Write-Host 'uv could not be found. If it was just installed, open a new terminal and run this again.'
    }
    exit 1
}
$Tools, $Bin = @(Get-UvFolders)
if (-not (Test-UvFolder $Tools) -or -not (Test-UvFolder $Bin)) {
    Write-Host "uv did not give usable folders for its tools: '$Tools' and '$Bin'. Nothing was changed."
    exit 1
}
$Installed = Join-Path $Tools 'winfo'
$Program = Join-Path $Installed 'Scripts\winfo.exe'
$Command = Join-Path $Bin 'winfo.exe'

# 3. Before anything is closed: fetch Python and Qt and see that this wheel loads with them. An update that could not
# be downloaded would otherwise leave no winfo at all.
if (-not $Uninstall) {
    Write-Host "Checking $(Split-Path $Wheel -Leaf), and fetching what it needs"
    # -P: not to load a winfo folder that happens to be where this is run from.
    Invoke-Uv tool run --isolated --refresh-package winfo --python 3.14 --from $Wheel python -P -c 'import winfo.cli_tools.app, winfo.ui.controller, winfo.ui.settings'
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'This winfo could not be fetched or loaded; see the messages above. Nothing was changed.'
        exit 1
    }
}

# 4. A running winfo keeps its files locked
$WasRunning = [bool](Get-WinfoProcess)
Close-Winfo
if ((Get-WinfoProcess) -or (Get-UnknownWinfo)) {
    Write-Host 'winfo is still running (as administrator?). Quit it from its tray icon, then run this again.'
    exit 1
}

if ($Uninstall) {
    Invoke-Uv tool uninstall winfo
    if ($LASTEXITCODE -ne 0) { exit 1 }
    Write-Host "winfo is removed. Your settings are still in $env:LOCALAPPDATA\winfo"
    exit 0
}

# 5. Install or update
Write-Host "Installing $(Split-Path $Wheel -Leaf)"
Invoke-Uv tool install --force --reinstall-package winfo --python 3.14 $Wheel
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Program)) {
    Write-Host 'Installing failed; see the messages above.'
    if ($WasRunning -and (Test-Path -LiteralPath $Program)) {
        Write-Host 'Starting the winfo that was there'
        Start-Process $Program
    }
    exit 1
}

# 6. Shortcuts: always in the Start menu, at login only if asked for
$Missing = @()
if (-not (New-WinfoShortcut $Programs)) { $Missing += 'in the Start menu' }
if ($StartAtLogin -and -not (New-WinfoShortcut $Startup)) { $Missing += 'for starting at login' }

# 7. Start it
if (-not $NoStart) { Start-Process $Program }
if ($Missing) {
    Write-Host "winfo is installed, but no shortcut could be made $($Missing -join ' or '). See $env:LOCALAPPDATA\winfo\winfo.log"
    exit 1
}
Write-Host 'Done. winfo is in the Start menu, and while it runs in the tray.'
if (-not $StartAtLogin) { Write-Host 'To start it when you sign in, turn on "Start at login" in its tray menu.' }

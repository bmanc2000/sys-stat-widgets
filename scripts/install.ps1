# sys-stat-widgets installer: installs or updates sys-stat-widgets for the current Windows user. No admin rights needed.
#
# From the web, the latest release:
#
#   irm https://github.com/bmanc2000/sys-stat-widgets/releases/latest/download/install.ps1 | iex
#
# With options, which "iex" can't take:
#
#   & ([scriptblock]::Create((irm https://github.com/bmanc2000/sys-stat-widgets/releases/latest/download/install.ps1))) -StartAtLogin
#
# Or beside a wheel (sys_stat_widgets-*.whl):
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# Run it again to update. Everything is inside a script block, so nothing it sets stays in your PowerShell session,
# and it never ends that session.
& {
    [CmdletBinding()]
    param(
        [string]$Wheel,          # the wheel to install, a file or a web address; otherwise see "The wheel" below
        [switch]$StartAtLogin,   # also start sys-stat-widgets when you sign in; without this nothing about that is changed
        [switch]$NoStart,        # don't start sys-stat-widgets afterwards
        [switch]$Uninstall       # remove sys-stat-widgets and its shortcuts; settings are kept
    )

    # No global $ErrorActionPreference = 'Stop': in Windows PowerShell 5.1 it turns any stderr line from a native
    # program (uv prints progress there) into a fatal error. Exit codes are checked instead.

    # The release workflow puts the release's version here, so that each release's script installs that release.
    $Version = '__VERSION__'
    $Releases = 'https://github.com/bmanc2000/sys-stat-widgets/releases/download'
    # The file this runs from; empty when it was piped into iex or made into a script block.
    $File = $MyInvocation.MyCommand.ScriptBlock.File
    # How to run this again, for a message
    $Options = ''
    if ($Wheel) { $Options += " -Wheel `"$Wheel`"" }
    if ($StartAtLogin) { $Options += ' -StartAtLogin' }
    if ($NoStart) { $Options += ' -NoStart' }
    $Web = 'irm https://github.com/bmanc2000/sys-stat-widgets/releases/latest/download/install.ps1'
    if ($File) { $Again = "powershell -ExecutionPolicy Bypass -File `"$File`"$Options" }
    elseif ($Options) { $Again = "& ([scriptblock]::Create(($Web)))$Options" }
    else { $Again = "$Web | iex" }
    $Programs = [Environment]::GetFolderPath('Programs')
    $Startup = [Environment]::GetFolderPath('Startup')

    function Stop-Install([string]$Message) {
        Write-Host $Message
        # "exit" from a script piped into iex would close the user's PowerShell; an error does not.
        if ($File) { exit 1 }
        throw 'The sys-stat-widgets installer stopped; see the message above.'
    }

    function Find-Uv {
        # sys-stat-widgets needs uv 0.9 or newer. An older one is left as it is and only used to run a newer one.
        $found = Get-Command uv -ErrorAction SilentlyContinue
        if (-not $found) { return $null }
        if ("$(& uv --version)" -match '(\d+)\.(\d+)' -and ([int]$Matches[1] -gt 0 -or [int]$Matches[2] -ge 9)) {
            return @('uv')
        }
        return @('uv', 'tool', 'run', 'uv@latest')
    }

    function Invoke-Uv {
        $rest = @($Uv | Select-Object -Skip 1) + $args
        & $Uv[0] @rest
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

    function Get-AppProcess {
        # Only what runs from the installed sys-stat-widgets, not one started from a source folder.
        # The path is read once, here and below: it is gone as soon as the program ends, and an error would end the step halfway.
        $folder = "$Installed\"
        Get-Process sys-stat-widgets, pythonw -ErrorAction SilentlyContinue |
            Where-Object { $path = $_.Path; $path -and ($path.StartsWith($folder, 'OrdinalIgnoreCase') -or $path -eq $Command) }
    }

    function Get-UnknownApp {
        # One started as administrator hides its path, so it can't be told whether it uses these files.
        $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
        Get-Process sys-stat-widgets, winfo -ErrorAction SilentlyContinue | Where-Object { -not $_.Path -and $_.SessionId -eq $session }
    }

    function Close-App {
        if (-not (Get-AppProcess)) { return }
        Write-Host 'Closing the running sys-stat-widgets'
        # Asked to quit it saves its settings and gives back reserved screen space.
        if (Test-Path $Program) { Start-Process $Program '--quit' -Wait }
        for ($i = 0; $i -lt 50 -and (Get-AppProcess); $i++) { Start-Sleep -Milliseconds 200 }
        Get-AppProcess | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 500
    }

    function Get-StatusLineProcess {
        # Claude Code runs sys-stat-widgets-statusline, which starts the python.exe of the installed sys-stat-widgets.
        $folder = "$Installed\"
        Get-Process sys-stat-widgets-statusline, sys-stat-widgets-claude-setup, python -ErrorAction SilentlyContinue |
            Where-Object { $path = $_.Path; $path -and ($path.StartsWith($folder, 'OrdinalIgnoreCase') -or
                (($_.Name -ne 'python') -and $path.StartsWith("$Bin\", 'OrdinalIgnoreCase'))) }
    }

    function Suspend-StatusLine {
        # Claude Code can start it at any moment, and uv stops halfway, with sys-stat-widgets half removed, if a file is in use.
        # A program that runs can be renamed, and then no new one starts. Each run takes a fraction of a second.
        if (Test-Path -LiteralPath $StatusLine) {
            Remove-Item -LiteralPath "$StatusLine.paused" -ErrorAction SilentlyContinue
            Rename-Item -LiteralPath $StatusLine -NewName 'sys-stat-widgets-statusline.exe.paused' -ErrorAction SilentlyContinue
        }
        for ($i = 0; $i -lt 15 -and (Get-StatusLineProcess); $i++) { Start-Sleep -Milliseconds 200 }
        Get-StatusLineProcess | Stop-Process -Force -ErrorAction SilentlyContinue
        for ($i = 0; $i -lt 10 -and (Get-StatusLineProcess); $i++) { Start-Sleep -Milliseconds 200 }
    }

    function Resume-StatusLine {
        # After an update uv has put a new one there. If nothing was updated, the old one comes back.
        if (-not (Test-Path -LiteralPath "$StatusLine.paused")) { return }
        if (Test-Path -LiteralPath $StatusLine) {
            Remove-Item -LiteralPath "$StatusLine.paused" -ErrorAction SilentlyContinue
        } else {
            Rename-Item -LiteralPath "$StatusLine.paused" -NewName 'sys-stat-widgets-statusline.exe' -ErrorAction SilentlyContinue
        }
    }

    function Disconnect-StatusLine([string]$Name) {
        # Takes the app's line out of Claude Code's settings.json, after a copy. Another program's line stays.
        $Setup = Join-Path $Bin "$Name-claude-setup.exe"
        if (-not (Test-Path -LiteralPath $Setup)) { return }
        try {
            & $Setup --remove | Write-Host
            if ($LASTEXITCODE -eq 0) { return }
        } catch {
            Write-Host $_
        }
        Write-Host 'Claude Code still has the status line of this app. Remove "statusLine" from .claude\settings.json in your user folder.'
    }

    # Up to 1.0 the app was called winfo. That one is replaced: closed, its line in Claude Code's settings.json changed,
    # and removed once this one is installed. The app itself takes over the folder with its settings when it starts.
    function Get-FormerProcess {
        $folder = "$Former\"
        Get-Process winfo, pythonw, python, winfo-statusline, winfo-claude-setup -ErrorAction SilentlyContinue |
            Where-Object { $path = $_.Path; $path -and ($path.StartsWith($folder, 'OrdinalIgnoreCase') -or
                ($_.Name -like 'winfo*' -and $path.StartsWith("$Bin\", 'OrdinalIgnoreCase'))) }
    }

    function Close-Former {
        if ((Get-FormerProcess) -and (Test-Path -LiteralPath $FormerProgram)) {
            Write-Host 'Closing the running winfo'
            Start-Process $FormerProgram '--quit' -Wait
        }
        for ($i = 0; $i -lt 25 -and (Get-FormerProcess); $i++) { Start-Sleep -Milliseconds 200 }
        Get-FormerProcess | Stop-Process -Force -ErrorAction SilentlyContinue
        for ($i = 0; $i -lt 10 -and (Get-FormerProcess); $i++) { Start-Sleep -Milliseconds 200 }
    }

    function Remove-Former {
        # Without its status line command Claude Code can't start a new one while uv works.
        Remove-Item -LiteralPath (Join-Path $Bin 'winfo-statusline.exe') -ErrorAction SilentlyContinue
        Close-Former
        Invoke-Uv tool uninstall winfo
        if ($LASTEXITCODE -ne 0) { Write-Host 'uv could not remove winfo. To try again, run: uv tool uninstall winfo' }
        Remove-Item -LiteralPath (Join-Path $Programs 'winfo.lnk'), (Join-Path $Startup 'winfo.lnk') -ErrorAction SilentlyContinue
    }

    function Move-StatusLine {
        # Only if Claude Code's status line is that of winfo. Another program's stays.
        $Setup = Join-Path $Bin 'sys-stat-widgets-claude-setup.exe'
        try {
            & $Setup --replace-winfo | Write-Host
            if ($LASTEXITCODE -eq 0) { return }
        } catch {
            Write-Host $_
        }
        Write-Host "Claude Code's status line could not be changed. Click Connect on the Claude page of the settings."
    }

    function New-AppShortcut([string]$Folder) {
        # The installed sys-stat-widgets makes it: WScript.Shell can't do names outside the PC's code page. Returns whether it did.
        try {
            $made = Start-Process -FilePath $Program -ArgumentList '--make-shortcut', "`"$Folder`"" -Wait -PassThru -ErrorAction Stop
        } catch {
            Write-Host $_
            return $false
        }
        return $made.ExitCode -eq 0
    }

    # 1. The wheel: the one named; else this release's own, beside this script or from the web; else (a script
    # without a version, as in the source folder) the newest one beside it or in ..\dist.
    if (-not $Uninstall) {
        if (-not $Wheel -and $Version -match '^\d') {
            $Name = "sys_stat_widgets-$Version-py3-none-any.whl"
            if ($File -and (Test-Path -LiteralPath (Join-Path (Split-Path $File) $Name))) {
                $Wheel = Join-Path (Split-Path $File) $Name
            } else {
                $Wheel = "$Releases/v$Version/$Name"
            }
        }
        if (-not $Wheel -and $File) {
            $Here = Split-Path $File
            $Wheel = Get-ChildItem $Here, (Join-Path $Here '..\dist') -Filter 'sys_stat_widgets-*.whl' -ErrorAction SilentlyContinue |
                Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
        }
        if ($Wheel -notmatch '^https?://') {
            if (-not $Wheel -or -not (Test-Path -LiteralPath $Wheel -PathType Leaf)) {
                Stop-Install 'No sys-stat-widgets wheel found. Put sys_stat_widgets-*.whl beside this script, or name it with -Wheel.'
            }
            $Wheel = (Resolve-Path -LiteralPath $Wheel).ProviderPath
        }
    }

    # Uninstalling removes the shortcuts first, which needs neither uv nor the program
    if ($Uninstall) {
        Remove-Item -LiteralPath (Join-Path $Programs 'sys-stat-widgets.lnk'), (Join-Path $Startup 'sys-stat-widgets.lnk') -ErrorAction SilentlyContinue
    }

    # 2. uv, which brings its own Python 3.14 if the PC has none
    $Uv = @(Find-Uv)
    if (-not $Uv -and -not $Uninstall) {
        Write-Host 'uv was not found; installing it from https://astral.sh/uv'
        # In a process of its own: Astral's script ends with "exit" when it fails, which would close this window.
        powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 -ErrorAction Stop | iex'
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
        $Uv = @(Find-Uv)
    }
    if (-not $Uv) {
        if ($Uninstall) {
            Stop-Install 'The shortcuts are removed, but uv was not found, so the program itself is still installed.'
        }
        Stop-Install 'uv could not be found. If it was just installed, open a new terminal and run this again.'
    }
    $Tools, $Bin = @(Get-UvFolders)
    if (-not (Test-UvFolder $Tools) -or -not (Test-UvFolder $Bin)) {
        Stop-Install "uv did not give usable folders for its tools: '$Tools' and '$Bin'. Nothing was changed."
    }
    $Installed = Join-Path $Tools 'sys-stat-widgets'
    $Program = Join-Path $Installed 'Scripts\sys-stat-widgets.exe'
    $Command = Join-Path $Bin 'sys-stat-widgets.exe'
    $StatusLine = Join-Path $Bin 'sys-stat-widgets-statusline.exe'
    $Former = Join-Path $Tools 'winfo'
    $FormerProgram = Join-Path $Former 'Scripts\winfo.exe'
    $HasFormer = Test-Path -LiteralPath $Former

    # 3. Before anything is closed: fetch Python and Qt and see that this wheel loads with them. An update that could not
    # be downloaded would otherwise leave no sys-stat-widgets at all.
    if (-not $Uninstall) {
        Write-Host "Checking $([IO.Path]::GetFileName($Wheel)), and fetching what it needs"
        # -P: not to load a sys-stat-widgets folder that happens to be where this is run from.
        Invoke-Uv tool run --isolated --refresh-package sys-stat-widgets --python 3.14 --from $Wheel python -P -c 'import sys_stat_widgets.cli_tools.app, sys_stat_widgets.ui.controller, sys_stat_widgets.ui.settings'
        if ($LASTEXITCODE -ne 0) {
            Stop-Install 'This sys-stat-widgets could not be fetched or loaded; see the messages above. Nothing was changed.'
        }
    }

    # 4. A running sys-stat-widgets keeps its files locked, and so does its status line in Claude Code
    try {
        Suspend-StatusLine
        if (Get-StatusLineProcess) {
            Stop-Install 'sys-stat-widgets-statusline is still running (as administrator?). Close Claude Code, then run this again. Nothing was changed.'
        }
        $WasRunning = [bool](Get-AppProcess)
        $FormerWasRunning = $HasFormer -and [bool](Get-Process winfo -ErrorAction SilentlyContinue)
        Close-App
        if ($HasFormer) { Close-Former }
        if ((Get-AppProcess) -or (Get-UnknownApp)) {
            Stop-Install 'sys-stat-widgets (or winfo, its former name) is still running (as administrator?). Quit it from its tray icon, then run this again.'
        }

        if ($Uninstall) {
            if ($HasFormer) {
                Disconnect-StatusLine 'winfo'
                Remove-Former
                if (-not (Test-Path -LiteralPath $Installed)) {
                    Write-Host "winfo is removed. Your settings are still in $env:LOCALAPPDATA\winfo"
                    return
                }
            }
            Disconnect-StatusLine 'sys-stat-widgets'
            Invoke-Uv tool uninstall sys-stat-widgets
            if ($LASTEXITCODE -ne 0) { Stop-Install 'uv could not remove sys-stat-widgets; see the messages above.' }
            Remove-Item -LiteralPath "$StatusLine.paused" -ErrorAction SilentlyContinue
            Write-Host "sys-stat-widgets is removed. Your settings are still in $env:LOCALAPPDATA\sys-stat-widgets"
            return
        }

        # 5. Install or update
        Write-Host "Installing $([IO.Path]::GetFileName($Wheel))"
        Invoke-Uv tool install --force --reinstall-package sys-stat-widgets --python 3.14 $Wheel
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Program)) {
            if ($WasRunning -and (Test-Path -LiteralPath $Program)) {
                Write-Host 'Starting the sys-stat-widgets that was there'
                Start-Process $Program
            } elseif ($FormerWasRunning -and (Test-Path -LiteralPath $FormerProgram)) {
                Write-Host 'Starting winfo again, which is still installed'
                Start-Process $FormerProgram
            }
            if (Test-Path -LiteralPath $Program) { Stop-Install "Installing failed; see the messages above. To try again, run:`n  $Again" }
            Stop-Install "Installing failed; see the messages above. sys-stat-widgets is not installed now. Your settings are kept. To install it, run:`n  $Again"
        }
    } finally {
        Resume-StatusLine
    }

    if ($HasFormer) {
        Write-Host 'Replacing winfo, the former name of this app. Settings and history are kept.'
        if (Test-Path -LiteralPath (Join-Path $Startup 'winfo.lnk')) { $StartAtLogin = $true }
        Move-StatusLine
        Remove-Former
    }

    # 6. Shortcuts: always in the Start menu, at login only if asked for
    $Missing = @()
    if (-not (New-AppShortcut $Programs)) { $Missing += 'in the Start menu' }
    if ($StartAtLogin -and -not (New-AppShortcut $Startup)) { $Missing += 'for starting at login' }

    # 7. Start it
    if (-not $NoStart) { Start-Process $Program }
    if (Test-Path -LiteralPath (Join-Path $Tools 'claude-usage')) {
        Write-Host 'claude-usage is installed too. sys-stat-widgets now shows the same: turn on the Claude gadgets in its settings.'
        Write-Host 'Nothing of claude-usage was changed or removed.'
    }
    if ($Missing) {
        Stop-Install "sys-stat-widgets is installed, but no shortcut could be made $($Missing -join ' or '). See $env:LOCALAPPDATA\sys-stat-widgets\sys-stat-widgets.log"
    }
    Write-Host 'Done. sys-stat-widgets is in the Start menu, and while it runs in the tray.'
    if (-not $StartAtLogin) { Write-Host 'To start it when you sign in, turn on "Start at login" in its tray menu.' }
} @args

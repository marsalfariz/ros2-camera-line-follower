param(
    [ValidateSet('demo', 'verify', 'verify-headless', 'setup-only')]
    [string]$Mode = 'demo'
)

$ErrorActionPreference = 'Stop'
$Project = Split-Path -Parent $PSScriptRoot
$Jammy = 'Ubuntu-22.04'
$architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$systemDir = if ($env:PROCESSOR_ARCHITEW6432) { 'Sysnative' } else { 'System32' }
$Wsl = Join-Path $env:WINDIR "$systemDir\wsl.exe"

function Read-Wsl([string[]]$Arguments) {
    # Windows PowerShell may decode WSL's UTF-16 list as text containing NULs.
    $ErrorActionPreference = 'Continue'
    $output = & $Wsl @Arguments 2>&1
    $code = $LASTEXITCODE
    [pscustomobject]@{
        Code = $code
        Text = ($output | Out-String).Replace([string][char]0, '').Trim()
    }
}

function Invoke-WslAdmin([string[]]$Arguments) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        $installer = Start-Process -FilePath $Wsl -ArgumentList $Arguments -NoNewWindow -Wait -PassThru
    } else {
        $installer = Start-Process -FilePath $Wsl -ArgumentList $Arguments -Verb RunAs -Wait -PassThru
    }
    return $installer.ExitCode
}

function Test-NoDistros($Result) {
    return $Result.Text -match 'WSL_E_DEFAULT_DISTRO_NOT_FOUND|WSL_E_NO_DISTRO|has no installed distributions'
}

function Stop-ForWslError([string]$Step, $Result) {
    $message = "$Step (exit $($Result.Code)). $($Result.Text)"
    if ($Result.Text -match 'HCS_E_HYPERV_NOT_INSTALLED|0x80370102') {
        $message += ' Check hardware virtualization in UEFI/BIOS and the Windows Virtual Machine Platform feature. For a virtual machine, the host may need nested virtualization.'
    }
    throw $message
}

function Get-Distros {
    $list = Read-Wsl -Arguments @('--list', '--verbose')
    if ($list.Code -ne 0) {
        if (Test-NoDistros $list) { return }
        Stop-ForWslError 'Cannot list WSL distributions' $list
    }
    foreach ($line in ($list.Text -split '\r?\n')) {
        if ($line -match '^\s*\*?\s*(?<name>.+?)\s{2,}\S.*?\s{2,}(?<version>[12])\s*$') {
            [pscustomobject]@{ Name = $Matches['name']; Version = [int]$Matches['version'] }
        }
    }
}

function Test-Jammy([string]$Name) {
    $result = Read-Wsl -Arguments @('-d', $Name, '--exec', '/bin/cat', '/etc/os-release')
    if ($result.Code -ne 0) { Stop-ForWslError "Could not start $Name" $result }
    return ($result.Text -match '(?m)^ID="?ubuntu"?\s*$' -and
            $result.Text -match '(?m)^VERSION_CODENAME="?jammy"?\s*$')
}

function Select-Jammy($Distros) {
    $candidates = $Distros | Where-Object { $_.Name -match '^(Ubuntu(?:$|[- _])|Robotika-Jammy(?:$|-))' }
    foreach ($candidate in ($candidates | Sort-Object { $_.Name -ne $Jammy })) {
        # Versioned names for other Ubuntu releases can be left asleep.
        if ($candidate.Name -match '^Ubuntu-\d{2}\.\d{2}$' -and $candidate.Name -ne $Jammy) { continue }
        if (Test-Jammy $candidate.Name) { return $candidate }
        Write-Host "Skipping $($candidate.Name) because its installed release is not Jammy."
    }
}

function Install-Jammy($Distros, [ref]$Selected) {
    $name = $Jammy
    if ($Distros.Name -contains $name) {
        $name = 'Robotika-Jammy'
        for ($i = 2; $Distros.Name -contains $name; $i++) { $name = "Robotika-Jammy-$i" }
        Write-Host "Ubuntu-22.04 is occupied. Installing a separate $name instance."
    }
    $argsForInstall = @('--install', '-d', $Jammy)
    if ($name -ne $Jammy) { $argsForInstall += @('--name', $name) }
    Write-Host 'If Ubuntu opens its first-run setup, create your Linux user and type exit when it reaches the shell.'
    & $Wsl @argsForInstall --web-download
    $status = $LASTEXITCODE
    if ($status -eq 3010) { Write-Host 'Restart Windows and reopen this launcher.'; exit 3 }
    $installed = Get-Distros | Where-Object Name -eq $name | Select-Object -First 1
    if (-not $installed -and $status -ne 0) {
        Write-Host 'The web installer failed. Trying the Microsoft Store source.'
        & $Wsl @argsForInstall
        $status = $LASTEXITCODE
        if ($status -eq 3010) { Write-Host 'Restart Windows and reopen this launcher.'; exit 3 }
        $installed = Get-Distros | Where-Object Name -eq $name | Select-Object -First 1
    }
    if (-not $installed) { throw "Ubuntu provisioning did not register $name (exit $status). Check the installation output above." }
    if (-not (Test-Jammy $installed.Name)) { throw 'The installed distribution did not report Ubuntu Jammy.' }
    $Selected.Value = $installed
}

function Update-Wsl {
    $status = Invoke-WslAdmin -Arguments @('--update', '--web-download')
    if ($status -notin 0, 3010) {
        Write-Host 'The web update failed. Trying the Microsoft Store update.'
        $status = Invoke-WslAdmin -Arguments @('--update')
    }
    if ($status -eq 3010) { Write-Host 'Windows requested a restart. Reopen this launcher after restarting.'; exit 3 }
    if ($status -ne 0) { throw "WSL update exited with code $status. Check the installer output." }
}

function Test-WslDisplay([string]$Name) {
    $probe = Read-Wsl -Arguments @('-d', $Name, '--cd', $Project,
        '--exec', '/bin/bash', './Start_Linux.sh', '--check-wslg')
    if ($probe.Code -eq 0 -and $probe.Text -match '(?m)^WSLG: ready') {
        return $true
    }
    if ($probe.Code -ne 4 -or $probe.Text -notmatch '(?m)^WSLG: ') {
        Stop-ForWslError 'Ubuntu display check could not run' $probe
    }
    Write-Host $probe.Text
    return $false
}

function Test-WslGraphicsDisabled {
    $path = Join-Path $env:USERPROFILE '.wslconfig'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
    $settings = Get-Content -LiteralPath $path -Raw
    if ($settings -match '(?ims)^\s*\[wsl2\][^\r\n]*\r?\n(?<section>.*?)(?=^\s*\[|\z)') {
        return $Matches['section'] -match '(?im)^\s*guiApplications\s*=\s*false\b'
    }
    return $false
}

function Enable-WslGraphics {
    $path = Join-Path $env:USERPROFILE '.wslconfig'
    $original = [IO.File]::ReadAllText($path)
    $sections = [regex]::new('(?ims)^\s*\[wsl2\][^\r\n]*\r?\n.*?(?=^\s*\[|\z)')
    $disabled = [regex]::new('(?im)^(\s*guiApplications\s*=\s*)false\b')
    $updated = $sections.Replace($original, { param($section) $disabled.Replace($section.Value, '${1}true') }, 1)
    if ($original -cne $updated) {
        $backup = "$path.robotika-$([guid]::NewGuid().ToString('N').Substring(0,8)).bak"
        Copy-Item -LiteralPath $path -Destination $backup
        [IO.File]::WriteAllText($path, $updated, [Text.UTF8Encoding]::new($false))
        Write-Host "Enabled WSLg. Backup: $backup"
    }
}

function Start-Project {
    if (-not (Test-Path -LiteralPath (Join-Path $Project 'Start_Linux.sh') -PathType Leaf)) {
        throw 'Extract the entire ZIP before opening Start_Windows.cmd.'
    }
    $win = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    if ([int]$win.CurrentBuildNumber -lt 19044 -or $architecture -notin 'AMD64', 'ARM64') {
        throw 'Use Windows 11 or Windows 10 build 19044+ on x64 or ARM64, with virtualization support.'
    }
    if (-not (Test-Path -LiteralPath $Wsl -PathType Leaf)) {
        throw 'wsl.exe is missing. Install current Windows updates and run this wizard again.'
    }

    Write-Host '[1/3] Checking Windows Subsystem for Linux (Auto Setup)'
    $version = Read-Wsl -Arguments @('--version')
    $inventory = Read-Wsl -Arguments @('--list', '--verbose')
    if ($inventory.Text -match 'E_ACCESSDENIED|access is denied') {
        Stop-ForWslError 'Windows denied this session access to WSL' $inventory
    }
    $noDistros = Test-NoDistros $inventory
    $missingFeature = $inventory.Text -match 'WSL_E_WSL_OPTIONAL_COMPONENT_REQUIRED|WSL_E_WSL_NOT_INSTALLED|WSL_E_NOT_INSTALLED|0x8007019e'
    $wantsGui = $Mode -in 'demo', 'verify'
    if ($missingFeature -or ($version.Code -ne 0 -and $noDistros)) {
        Write-Host 'Windows will ask for administrator permission to enable WSL 2.'
        $status = Invoke-WslAdmin -Arguments @('--install', '--no-distribution')
        if ($status -notin 0, 3010) {
            $status = Invoke-WslAdmin -Arguments @('--install', '--no-distribution', '--web-download')
        }
        if ($status -notin 0, 3010) {
            throw "WSL installation exited with code $status. Read the Windows installer message."
        }
        $version = Read-Wsl -Arguments @('--version')
        $afterInstall = Read-Wsl -Arguments @('--list', '--verbose')
        if ($status -eq 3010 -or $version.Code -ne 0 -or
            $afterInstall.Text -match 'WSL_E_WSL_OPTIONAL_COMPONENT_REQUIRED|WSL_E_WSL_NOT_INSTALLED|WSL_E_NOT_INSTALLED|0x8007019e') {
            Write-Host 'Restart Windows and open Start_Windows.cmd again.'
            exit 3
        }
    } elseif ($inventory.Code -ne 0 -and -not $noDistros) {
        Stop-ForWslError 'Cannot list WSL distributions' $inventory
    }

    if ($version.Code -ne 0 -or ($wantsGui -and $version.Text -notmatch '(?im)^\s*WSLg[^\r\n]*:')) {
        Write-Host 'Updating the older WSL runtime.'
        Update-Wsl
    }
    $distros = @(Get-Distros)
    Write-Host '[2/3] Checking Ubuntu 22.04'
    $distro = Select-Jammy $distros
    if (-not $distro) { Install-Jammy $distros ([ref]$distro) }
    Write-Host "Using $($distro.Name) (Ubuntu 22.04)."
    if ($distro.Version -eq 1) {
        Write-Host "Converting $($distro.Name) to WSL 2."
        & $Wsl --set-version $distro.Name 2
        if ($LASTEXITCODE -ne 0) { throw 'WSL 2 conversion failed. Check the virtualization or restart message above.' }
    }

    if ($wantsGui -and -not (Test-WslDisplay $distro.Name)) {
        $guiDisabled = Test-WslGraphicsDisabled
        if ($guiDisabled) {
            $answer = Read-Host 'GUI apps are disabled in .wslconfig. Back up the file and enable WSLg? [y/N]'
            if ($answer -match '^(y|yes)$') {
                Enable-WslGraphics
                $guiDisabled = Test-WslGraphicsDisabled
            }
        }
        if (-not $guiDisabled) {
            $answer = Read-Host 'Restart all WSL sessions now? Save work in them first. [y/N]'
            if ($answer -match '^(y|yes)$') {
                $stop = Read-Wsl -Arguments @('--shutdown')
                if ($stop.Code -ne 0) { Stop-ForWslError 'Could not restart WSL' $stop }
                if (Test-WslDisplay $distro.Name) {
                    Write-Host 'WSLg is ready after the restart.'
                    Start-Linux $distro.Name $Mode
                }
            }
        }
        Write-Host 'For verification without GUI windows, run Start_Windows.cmd verify-headless.'
        $answer = Read-Host 'Run verification without windows now? [y/N]'
        if ($answer -match '^(y|yes)$') { Start-Linux $distro.Name 'verify-headless' }
        exit 4
    }
    Start-Linux $distro.Name $Mode
}

function Start-Linux([string]$Name, [string]$LinuxMode) {
    Write-Host '[3/3] Starting the Linux dependency check and project'
    & $Wsl -d $Name --cd $Project --exec /bin/bash ./Start_Linux.sh $LinuxMode
    exit $LASTEXITCODE
}

try {
    Start-Project
} catch {
    Write-Host "Startup stopped. $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

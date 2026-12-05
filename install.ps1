# NanoApp installer for Windows (Windows PowerShell 5.1 or newer). Run it with:
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
#
# Steps, one printed line each; it stops at the first one that fails, says why and gives the line to run
# again. The same line a second time repairs a broken install and updates to the newest release.
#   1. uv: the one on PATH (or $env:UV); else uv's own installer, which writes only in your folders.
#   2. The version: $env:NANOAPP_VERSION (0.7.0 or v0.7.0) or the newest release. Never master.
#   3. The release's install-requirements.txt (its built wheels) and constraints.txt (the versions
#      it was tested with).
#   4. uv tool install of those wheels, with their own Python 3.14.
#   5. nanoapp --shortcuts: the icon (skipped when NANOAPP_NO_SHORTCUTS=1).
#   6. Start NanoApp (skipped when NANOAPP_NO_START=1).
# For CI only: NANOAPP_REQUIREMENTS is a local install-requirements.txt and NANOAPP_CONSTRAINTS a
# local constraints.txt; they replace steps 2 and 3.
#
# Uninstall (never touches your data folder):
#   nanoapp --shortcuts remove
#   uv tool uninstall nanoapp

$Repo = 'kodai2199/nanoapp'
$Line = "powershell -ExecutionPolicy ByPass -c `"irm https://raw.githubusercontent.com/$Repo/master/install.ps1 | iex`""
$script:Step = 'start'

if ($args -contains '-Help' -or $args -contains '--help') {
    Write-Host @"
NanoApp installer. Run:
  $Line

Environment (all optional):
  NANOAPP_VERSION=0.7.0     install this release instead of the newest
  NANOAPP_NO_SHORTCUTS=1    do not make the icon
  NANOAPP_NO_START=1        do not start NanoApp at the end
  UV=C:\path\to\uv.exe      use this uv

The same line again repairs a broken install and updates it.

Uninstall (never touches your data folder):
  nanoapp --shortcuts remove
  uv tool uninstall nanoapp
"@
    exit 0
}

# Windows PowerShell 5.1 may offer only old TLS to GitHub; a progress bar slows its downloads a lot.
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
$ProgressPreference = 'SilentlyContinue'
# Native programs write progress to stderr: that must not stop the script, their exit code decides.
$ErrorActionPreference = 'Continue'

$Work = Join-Path ([IO.Path]::GetTempPath()) ('nanoapp-install-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $Work | Out-Null

# Fail <why> [<detail file>]: the step, why, and the line to run again; then stop.
function Fail([string]$Why, [string]$Detail = '') {
    [Console]::Error.WriteLine("FAILED  $script:Step")
    [Console]::Error.WriteLine("  $Why")
    if ($Detail -and (Test-Path -LiteralPath $Detail)) {
        Get-Content -LiteralPath $Detail -Tail 15 | ForEach-Object { [Console]::Error.WriteLine("  | $_") }
    }
    [Console]::Error.WriteLine('Run it again:')
    [Console]::Error.WriteLine("  $Line")
    Remove-Item -LiteralPath $Work -Recurse -Force -ErrorAction SilentlyContinue
    exit 1
}

# Run <program> <arguments> <log>: the program's output goes to the log; returns its exit code.
function Run([string]$Exe, [string[]]$Arguments, [string]$Log) {
    & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $Log -Append -Encoding utf8
    return $LASTEXITCODE
}

function Get-File([string]$Url, [string]$File) {
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $File -ErrorAction Stop
}

# -- 1. uv --------------------------------------------------------------------------------------
$script:Step = 'uv'
$Uv = $null
if ($env:UV -and (Test-Path -LiteralPath $env:UV)) {
    $Uv = $env:UV
} else {
    $found = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $Uv = $found.Source }
}
if ($Uv) {
    $uvVersion = (& $Uv --version) -split ' ' | Select-Object -Index 1
    Write-Host "ok   uv $uvVersion ($Uv)"
} else {
    $installer = Join-Path $Work 'uv-install.ps1'
    try { Get-File 'https://astral.sh/uv/install.ps1' $installer } catch { Fail "could not download uv's installer from astral.sh: $_" }
    $log = Join-Path $Work 'uv.log'
    $shell = (Get-Process -Id $PID).Path
    if ((Run $shell @('-NoProfile', '-ExecutionPolicy', 'ByPass', '-File', $installer) $log) -ne 0) { Fail "uv's installer failed" $log }
    $home_ = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
    foreach ($dir in @($env:UV_INSTALL_DIR, $env:XDG_BIN_HOME, (Join-Path $home_ '.local\bin'), (Join-Path $home_ '.cargo\bin'))) {
        if ($dir -and (Test-Path -LiteralPath (Join-Path $dir 'uv.exe'))) { $Uv = Join-Path $dir 'uv.exe'; break }
    }
    if (-not $Uv) { Fail "uv's installer ran but left no uv.exe in $(Join-Path $home_ '.local\bin')" $log }
    $uvVersion = (& $Uv --version) -split ' ' | Select-Object -Index 1
    Write-Host "ok   uv $uvVersion (installed in $(Split-Path $Uv))"
}

# -- 2. version, 3. the release's files --------------------------------------------------------
$script:Step = 'version'
$Tag = ''
$Requirements = $null
if ($env:NANOAPP_REQUIREMENTS) {
    $Requirements = $env:NANOAPP_REQUIREMENTS
    if (-not (Test-Path -LiteralPath $Requirements)) { Fail "NANOAPP_REQUIREMENTS names a file that does not exist: $Requirements" }
    $Label = 'from NANOAPP_REQUIREMENTS'
} else {
    if ($env:NANOAPP_VERSION) {
        $Tag = 'v' + $env:NANOAPP_VERSION.TrimStart('v')
    } else {
        # The newest release is where /releases/latest redirects (sdk-v* releases are never the latest).
        try {
            $request = [Net.HttpWebRequest]::Create("https://github.com/$Repo/releases/latest")
            $request.AllowAutoRedirect = $false
            $response = $request.GetResponse()
            $location = [string]$response.Headers['Location']
            $response.Close()
        } catch {
            Fail "could not reach github.com to find the newest release: $_"
        }
        $Tag = $location.Substring($location.LastIndexOf('/') + 1)
    }
    if ($Tag -notmatch '^v\d') {
        $asked = if ($env:NANOAPP_VERSION) { $env:NANOAPP_VERSION } else { 'the newest' }
        Fail "no NanoApp release found (looked for $asked); say which with `$env:NANOAPP_VERSION = '0.7.0'"
    }
    $Label = $Tag.TrimStart('v')
    $script:Step = "files of $Tag"
    $Requirements = Join-Path $Work 'install-requirements.txt'
    try { Get-File "https://github.com/$Repo/releases/download/$Tag/install-requirements.txt" $Requirements } catch { Fail "could not download install-requirements.txt of release $Tag (is there such a release?): $_" }
}

$Constraints = $null
if ($env:NANOAPP_CONSTRAINTS) {
    $Constraints = $env:NANOAPP_CONSTRAINTS
    if (-not (Test-Path -LiteralPath $Constraints)) { Fail "NANOAPP_CONSTRAINTS names a file that does not exist: $Constraints" }
} elseif ($Tag) {
    $Constraints = Join-Path $Work 'constraints.txt'
    try { Get-File "https://github.com/$Repo/releases/download/$Tag/constraints.txt" $Constraints } catch { Fail "could not download constraints.txt of release $Tag (is there such a release?): $_" }
}

# The three wheels, one "<name> @ <url>" line each. The app is the main requirement: a bare name
# would be looked up on PyPI, where there is no NanoApp.
function Wheel-Line([string]$Name) {
    $rows = @(Get-Content -LiteralPath $Requirements | Where-Object { $_.StartsWith("$Name @ ") })
    if (-not $rows) { Fail "$Requirements has no line for $Name" }
    return $rows[0].Trim()
}
$AppLine = Wheel-Line 'nanoapp'
$CoreLine = Wheel-Line 'nanoapp-core'
$SdkLine = Wheel-Line 'nanoapp-sdk'

# -- 4. NanoApp ---------------------------------------------------------------------------------
$script:Step = "NanoApp $Label"
Write-Host "...  NanoApp $Label with its own Python 3.14 (downloads Python and Qt: a few minutes the first time)"
$log = Join-Path $Work 'install.log'
$install = @('tool', 'install', '--python', '3.14', '--force')
if ($Constraints) { $install += @('--constraints', $Constraints) }
$install += @($AppLine, '--with', $CoreLine, '--with', $SdkLine)
if ((Run $Uv $install $log) -ne 0) { Fail 'uv tool install failed' $log }
$binDir = (& $Uv tool dir --bin | Select-Object -First 1)
if ($LASTEXITCODE -ne 0 -or -not $binDir) { Fail 'uv could not say where it keeps tool programs' }
$NanoApp = Join-Path $binDir 'nanoapp.exe'
if (-not (Test-Path -LiteralPath $NanoApp)) { Fail "uv installed NanoApp but there is no $NanoApp" }
Write-Host "ok   NanoApp $Label (Python 3.14 included)"

# -- 5. icon ------------------------------------------------------------------------------------
if ($env:NANOAPP_NO_SHORTCUTS -eq '1') {
    Write-Host '--   icon skipped (NANOAPP_NO_SHORTCUTS=1)'
} else {
    $script:Step = 'icon'
    $log = Join-Path $Work 'shortcuts.log'
    if ((Run $NanoApp @('--shortcuts') $log) -ne 0) { Fail 'nanoapp --shortcuts failed' $log }
    Write-Host 'ok   Icon on the desktop and in the Start menu'
}

# -- 6. start -----------------------------------------------------------------------------------
if ($env:NANOAPP_NO_START -eq '1') {
    Write-Host '--   not started (NANOAPP_NO_START=1)'
} else {
    $script:Step = 'start'
    Write-Host 'Starting NanoApp...'
    Start-Process -FilePath $NanoApp -WindowStyle Hidden
}
Remove-Item -LiteralPath $Work -Recurse -Force -ErrorAction SilentlyContinue

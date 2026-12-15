# Moved out of ci.yml unchanged: runs in pwsh on the Windows runner, from the repository root.
$ErrorActionPreference = 'Stop'
# The manifests use schema 1.28, which a winget older than 1.28 rejects; the image carried 1.11, and
# Windows Server images may carry none. Either way, fetch the latest the way Microsoft documents.
function Get-WingetVersion {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { return [version]'0.0' }
  [version]((winget --version) -replace '^v', '')
}
if ((Get-WingetVersion) -lt [version]'1.28') {
  # PSResourceGet (built into PowerShell 7), not Install-PackageProvider: the NuGet provider's
  # bootstrap answered "No match was found" on every run from 9 Dec. Three tries for the gallery.
  foreach ($try in 1..3) {
    try {
      Install-PSResource -Name Microsoft.WinGet.Client -Repository PSGallery -TrustRepository -Quiet
      Repair-WinGetPackageManager -AllUsers -Latest -Force
      break
    } catch {
      if ($try -eq 3) { throw }
      Write-Host "winget upgrade, try $try failed: $($_.Exception.Message)"
      Start-Sleep -Seconds (20 * $try)
    }
  }
}
if ((Get-WingetVersion) -lt [version]'1.28') { throw "winget $(Get-WingetVersion) cannot read schema 1.28" }
# winget printed "Successfully installed" and then never returned on the runner. Its output goes to a
# file (no pipe a lingering child could hold open), the wait is bounded, and the processes still
# running are listed, so a hang names what stays.
function Invoke-Winget([string[]] $Arguments) {
  $out = Join-Path $env:RUNNER_TEMP 'winget.txt'
  $run = Start-Process -FilePath winget -ArgumentList $Arguments -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
  $null = $run.Handle  # keeps the exit code readable once it ends
  $ended = $run.WaitForExit(300000)
  Get-Content $out, "$out.err" -ErrorAction SilentlyContinue
  "winget $($Arguments[0]) ended: $ended at $(Get-Date -Format o)"
  Get-CimInstance Win32_Process | Where-Object { $_.Name -notmatch '^(svchost|conhost|RuntimeBroker)\.exe$' } |
    Sort-Object CreationDate | Select-Object -Last 20 ProcessId, ParentProcessId, Name, CreationDate, CommandLine |
    Format-Table -AutoSize -Wrap | Out-String -Width 300
  if (-not $ended) {
    Stop-Process -Id $run.Id -Force -ErrorAction SilentlyContinue
    throw "winget $($Arguments[0]) did not end in 5 minutes"
  }
  if ($run.ExitCode -ne 0) { throw "winget $($Arguments[0]) failed ($($run.ExitCode))" }
}
winget --version
$zip = (Get-ChildItem zips\*.zip).FullName
$folder = Split-Path $zip
$port = 8765
$url = "http://127.0.0.1:$port/" + (Split-Path $zip -Leaf)
uv run --no-project python scripts/package_manifests.py winget --zip $zip --url $url --out winget-files
Get-Content winget-files\*.yaml
winget validate --manifest winget-files
if ($LASTEXITCODE -ne 0) { throw "winget validate failed ($LASTEXITCODE)" }
$interpreter = uv python find 3.14
$server = Start-Process -FilePath $interpreter -ArgumentList '-m', 'http.server', $port, '--bind', '127.0.0.1', '--directory', $folder -PassThru -WindowStyle Hidden
try {
  Start-Sleep -Seconds 3
  winget settings --enable LocalManifestFiles
  # winget's archive scan flags the zip on the runner. Defender's verdict on the same zip is
  # printed first (it does not fail the step) so a real finding shows; then that scan is skipped.
  $defender = Join-Path $env:ProgramFiles 'Windows Defender\MpCmdRun.exe'
  if (Test-Path $defender) {
    & $defender -Scan -ScanType 3 -File $zip -DisableRemediation
    "Defender exit: $LASTEXITCODE (0 clean, 2 threat found)"
  }
  winget settings --enable LocalArchiveMalwareScanOverride
  Invoke-Winget @('install', '--manifest', 'winget-files', '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity', '--ignore-local-archive-malware-scan')
  $installed = Get-Date
} finally {
  Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
}
# The manifest puts the package's folder on PATH (no symlink alias: NanoApp.exe finds its Python
# from its own path, and a symlink elsewhere breaks that). This session's PATH does not have it yet.
# The folder is named after the package id (<publisher>.NanoApp_<source>): find it by its NanoApp.exe.
$package = (Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages') -Recurse -Depth 1 -Filter NanoApp.exe | Select-Object -First 1).Directory
if (-not $package) { throw 'no NanoApp.exe under the WinGet Packages folder' }
"package folder: $($package.FullName)"
$env:PATH = "$($package.FullName);$env:PATH"
# NanoApp.exe is a windowed program, so --version prints nothing there: its exit code, and the
# zip's own Python for the text. A launcher error is a message box nobody closes here, so the
# wait is bounded. -NoNewWindow starts it with CreateProcess: through the shell (the default) the
# start itself blocked, as on a security prompt for a downloaded file, before any wait began.
$exe = (Get-Command nanoapp).Source
"nanoapp on PATH: $exe at $(Get-Date -Format o)"
Get-Content $exe -Stream Zone.Identifier -ErrorAction SilentlyContinue
$started = Start-Process -FilePath $exe -ArgumentList '--version' -NoNewWindow -PassThru -RedirectStandardOutput (Join-Path $env:RUNNER_TEMP 'nanoapp.txt') -RedirectStandardError (Join-Path $env:RUNNER_TEMP 'nanoapp.err')
$null = $started.Handle  # keeps the exit code readable once it ends
if (-not $started.WaitForExit(120000)) {
  Stop-Process -Id $started.Id -Force -ErrorAction SilentlyContinue
  throw 'nanoapp --version on PATH did not end in 2 minutes (a launcher error box?)'
}
if ($started.ExitCode -ne 0) { throw "nanoapp --version on PATH: exit $($started.ExitCode)" }
$out = & (Join-Path $package.FullName 'python\python.exe') -m nanoapp --version
$out
if ($out -notmatch '^NanoApp ') { throw 'the installed package does not answer --version' }
# The release's zip says "zip"; winget cannot rewrite it, so the app tells winget by the folder.
$kind = & (Join-Path $package.FullName 'python\python.exe') -c "import pathlib, sys; from nanoapp_core import updates; print(updates.read_install(pathlib.Path(sys.prefix)).kind)"
"install kind: $kind"
if ($kind -ne 'winget') { throw "the installed package says kind $kind, not winget" }
# What the runs above wrote into the package's folder (it is meant to stay as unpacked), and its
# read-only files: winget's uninstall stopped on "remove_all: The directory is not empty" in python\.
$files = @(Get-ChildItem $package.FullName -Recurse -File -Force)
$written = @($files | Where-Object { $_.CreationTime -gt $installed -or $_.LastWriteTime -gt $installed })
"written into the package folder since the install: $($written.Count)"
$written | Select-Object -First 30 | ForEach-Object { "  $($_.FullName.Substring($package.FullName.Length)) $($_.Length) $($_.Attributes)" }
"read-only files in it: $(@($files | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReadOnly }).Count)"
# uninstall looks the package up in every source, and the msstore source cancels it until its
# agreements are accepted.
$uninstall = @('uninstall', '--manifest', 'winget-files', '--accept-source-agreements', '--disable-interactivity')
try {
  Invoke-Winget $uninstall
} catch {
  "left in the package folder after a failed uninstall:"
  Get-ChildItem $package.FullName -Recurse -Force -ErrorAction SilentlyContinue | Select-Object -First 20 | ForEach-Object { "  $($_.FullName)" }
  # A file written moments ago can still be held (a scan): one more try tells that from a lasting lock.
  "uninstall again in 15 s"
  Start-Sleep -Seconds 15
  Invoke-Winget $uninstall
}

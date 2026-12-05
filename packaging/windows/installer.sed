[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=%InstallPrompt%
DisplayLicense=%DisplayLicense%
FinishMessage=%FinishMessage%
TargetName=%TargetName%
FriendlyName=%FriendlyName%
AppLaunched=%AppLaunched%
PostInstallCmd=%PostInstallCmd%
AdminQuietInstCmd=%AdminQuietInstCmd%
UserQuietInstCmd=%UserQuietInstCmd%
SourceFiles=SourceFiles
[Strings]
InstallPrompt=
DisplayLicense=
FinishMessage=
TargetName=@TARGET@
FriendlyName=NanoApp @VERSION@
AppLaunched=powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\@SCRIPT@'; $code = $LASTEXITCODE; if ($code -ne 0) { Read-Host 'Press Enter to close' }; exit $code"
PostInstallCmd=<None>
AdminQuietInstCmd=powershell.exe -NoProfile -ExecutionPolicy Bypass -File @SCRIPT@
UserQuietInstCmd=powershell.exe -NoProfile -ExecutionPolicy Bypass -File @SCRIPT@
FILE0="@SCRIPT@"
[SourceFiles]
SourceFiles0=@SOURCE@
[SourceFiles0]
%FILE0%=

Unicode True
!include "MUI2.nsh"
!include "FileFunc.nsh"
!define APP "Technical Accent - CineSync AI"
!define REG "Software\Microsoft\Windows\CurrentVersion\Uninstall\TechnicalAccentCineSyncAI"
Name "${APP} v2.0"
OutFile "..\candidates\Technical-Accent-CineSync-AI-v2.0-Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\${APP}"
InstallDirRegKey HKCU "${REG}" "InstallLocation"
SetCompressor /FINAL zlib
VIProductVersion 2.0.0.0
VIAddVersionKey ProductName "${APP}"
VIAddVersionKey CompanyName "Technical Accent"
VIAddVersionKey FileDescription "${APP} Setup"
VIAddVersionKey FileVersion "2.0"
VIAddVersionKey LegalCopyright "Technical Accent"
!define MUI_ICON "..\package\assets\accent.ico"
!define MUI_UNICON "..\package\assets\accent.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\Install dependencies.cmd"
!define MUI_FINISHPAGE_RUN_TEXT "Set up core dependencies (asks before downloading)"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_RUN_FUNCTION Provision
Function Provision
SetOutPath "$INSTDIR"
ExecShell "open" "$INSTDIR\Install dependencies.cmd"
FunctionEnd
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\package\LICENSE"
!insertmacro MUI_PAGE_LICENSE "..\package\THIRD_PARTY_NOTICES.md"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
Var testmode
Function .onInit
${GetParameters} $0
ClearErrors
${GetOptions} $0 "/VERIFY" $1
IfErrors +2
StrCpy $testmode "yes"
FunctionEnd
Section "Editor" core
SectionIn RO
IfFileExists "$INSTDIR\*.*" 0 install
IfFileExists "$INSTDIR\ta-v2-local.marker" install
MessageBox MB_OK|MB_ICONSTOP "Choose an empty folder or a previous v2 installation." /SD IDOK
Abort
install:
SetOutPath "$INSTDIR"
File /r /x .cache /x __pycache__ "..\package\*"
WriteUninstaller "$INSTDIR\Uninstall.exe"
FileOpen $0 "$INSTDIR\ta-v2-local.marker" w
FileWrite $0 "$testmode"
FileClose $0
StrCmp $testmode "yes" isolated
WriteRegStr HKCU "${REG}" "DisplayName" "${APP}"
WriteRegStr HKCU "${REG}" "DisplayVersion" "2.0"
WriteRegStr HKCU "${REG}" "Publisher" "Technical Accent"
WriteRegStr HKCU "${REG}" "InstallLocation" "$INSTDIR"
WriteRegStr HKCU "${REG}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\${APP}.exe"
Goto done
isolated:
CreateShortcut "$INSTDIR\Start.lnk" "$INSTDIR\${APP}.exe"
done:
SectionEnd
Section /o "Desktop shortcut"
StrCmp $testmode "yes" +2
CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\${APP}.exe"
SectionEnd
Section "Uninstall"
IfFileExists "$INSTDIR\ta-v2-local.marker" +2
Abort
FileOpen $0 "$INSTDIR\ta-v2-local.marker" r
FileRead $0 $1
FileClose $0
StrCmp $1 "yes" isolated
ReadRegStr $2 HKCU "${REG}" "InstallLocation"
StrCmp $2 "$INSTDIR" 0 files
DeleteRegKey HKCU "${REG}"
Delete "$SMPROGRAMS\${APP}.lnk"
Delete "$DESKTOP\${APP}.lnk"
Goto files
isolated:
Delete "$INSTDIR\Start.lnk"
files:
!include "remove.nsh"
Delete "$INSTDIR\ta-v2-local.marker"
Delete "$INSTDIR\Uninstall.exe"
RMDir "$INSTDIR"
SectionEnd




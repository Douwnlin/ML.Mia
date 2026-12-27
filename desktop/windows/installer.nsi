Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
Name "MIA"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\MIA"
RequestExecutionLevel user
!include "MUI2.nsh"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_WELCOMEPAGE_TITLE "Install MIA"
!define MUI_WELCOMEPAGE_TEXT "MIA watches ten markets and trades them with paper money (SIM). It trades real money only if you set up LIVE yourself with your own Coinbase key.$\r$\n$\r$\nNo administrator rights are needed."
!define MUI_FINISHPAGE_RUN "$INSTDIR\MIA.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open MIA"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
VIProductVersion "${VER}.0"
VIAddVersionKey "ProductName" "MIA"
VIAddVersionKey "FileDescription" "MIA installer"
VIAddVersionKey "FileVersion" "${VER}"
VIAddVersionKey "ProductVersion" "${VER}"
VIAddVersionKey "LegalCopyright" ""
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\MIA"

; Nothing is replaced or removed until no copy of MIA is running any more.
!macro CheckClosed un
Function ${un}CheckClosed
  InitPluginsDir
  File "/oname=$PLUGINSDIR\closer.exe" "${CLOSER}"
  ExecWait '"$PLUGINSDIR\closer.exe" "$INSTDIR" /check' $0
  StrCmp $0 0 done
  MessageBox MB_OKCANCEL|MB_ICONINFORMATION "MIA is open. Choose OK to close it and continue. Your account and settings are kept." /SD IDOK IDOK again
  Abort
  again:
  DetailPrint "Closing MIA"
  ExecWait '"$PLUGINSDIR\closer.exe" "$INSTDIR"' $0
  StrCmp $0 0 done
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "MIA is still running. Restart the computer, then try again. Nothing has been changed." /SD IDCANCEL IDRETRY again
  Abort
  done:
FunctionEnd
!macroend
!insertmacro CheckClosed ""
!insertmacro CheckClosed "un."

Section
  Call CheckClosed
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  SetOutPath "$INSTDIR"
  File /r "${SRC}\*"
  CreateShortcut "$SMPROGRAMS\MIA.lnk" "$INSTDIR\MIA.exe" "" "$INSTDIR\mia.ico" 0
  CreateShortcut "$DESKTOP\MIA.lnk" "$INSTDIR\MIA.exe" "" "$INSTDIR\mia.ico" 0
  WriteRegStr HKCU "Software\Classes\AppUserModelId\app.mia.desktop" "DisplayName" "MIA"
  WriteRegStr HKCU "Software\Classes\AppUserModelId\app.mia.desktop" "IconUri" "$INSTDIR\mia.ico"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "MIA"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\mia.ico"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VER}"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)' ; Windows reloads its icons
SectionEnd

Section "Uninstall"
  Call un.CheckClosed
  IfFileExists "$INSTDIR\app\mia_start.py" 0 +2
  RMDir /r "$INSTDIR"
  Delete "$SMPROGRAMS\MIA.lnk"
  Delete "$DESKTOP\MIA.lnk"
  DeleteRegKey HKCU "${KEY}"
  DeleteRegKey HKCU "Software\Classes\AppUserModelId\app.mia.desktop"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "MIA"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete MIA's records, settings and saved keys? Coins that MIA bought in LIVE stay in your Coinbase account, and without the records MIA cannot sell them later." /SD IDNO IDNO keep
  RMDir /r "$LOCALAPPDATA\MIA"
  keep:
SectionEnd

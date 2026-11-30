@echo off
setlocal
if not defined TITR_RESONANCE_DIR set "TITR_RESONANCE_DIR=C:\Users\hodor\Documents\lab-MSU\Resonance2026\msvc64"
call "%TITR_RESONANCE_DIR%\env.bat"
cd /d "%TITR_RESONANCE_DIR%\bin"
recorderService.exe --serviceConfig "%~dp0recorder_nvx.json" %*

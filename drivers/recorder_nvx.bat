@echo off
setlocal
if not defined TITR_RESONANCE_DIR set "TITR_RESONANCE_DIR=R:\resonance_MEGCENTER"
call "%TITR_RESONANCE_DIR%\env.bat"
cd /d "%TITR_RESONANCE_DIR%\bin"
recorderService.exe --serviceConfig "%~dp0recorder_nvx.json" %*

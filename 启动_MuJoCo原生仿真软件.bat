@echo off
setlocal
cd /d "%~dp0"
if not defined EDGESOLDER_PYTHON set "EDGESOLDER_PYTHON=python"
if "%EDGESOLDER_PYTHON%"=="python" if exist "%USERPROFILE%\.conda\envs\usual\python.exe" set "EDGESOLDER_PYTHON=%USERPROFILE%\.conda\envs\usual\python.exe"
"%EDGESOLDER_PYTHON%" "mujoco_sim\run_sim.py" --viewer
pause

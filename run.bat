@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m outlier_radar %*
) else (
  python -m outlier_radar %*
)
if errorlevel 1 pause

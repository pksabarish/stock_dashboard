@echo off
REM Runs the stock alert using config.json in this folder.
cd /d "%~dp0"
python "%~dp0stock_alert.py" --config "%~dp0config.json" %*

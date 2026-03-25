@echo off
chcp 65001 > nul
title Qwen Agent Web UI
echo.
echo  Starting Qwen Agent Web UI...
echo  Browser will open automatically at http://localhost:8080
echo.
python "C:\Users\PC Gaming\qwen-coder\web_ui.py"
echo.
echo  Server stopped. Press any key to close.
pause > nul

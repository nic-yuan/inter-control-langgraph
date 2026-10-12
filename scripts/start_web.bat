@echo off
REM 启动三栏 Web 工作台（Windows）
REM 访问地址：http://127.0.0.1:8501 （可用环境变量 PORT 改端口）
chcp 65001 >nul
cd /d "%~dp0.."

if not exist .venv\Scripts\python.exe (
  echo [!] venv not found. Run scripts\setup.bat first.
  pause
  exit /b 1
)

echo === Starting specialist web workbench on port %PORT%8501 ===
set PYTHONIOENCODING=utf-8
.venv\Scripts\python -B -m src.specialist_web
pause

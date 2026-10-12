@echo off
REM 离线确定性引擎演示：不依赖 LLM，跑通 S0-S8 全流程并输出 7 份产出物（Windows）
chcp 65001 >nul
cd /d "%~dp0.."

if not exist .venv\Scripts\python.exe (
  echo [!] venv not found. Run scripts\setup.bat first.
  pause
  exit /b 1
)

set PYTHONIOENCODING=utf-8
.venv\Scripts\python scripts\run_specialist_check.py
pause

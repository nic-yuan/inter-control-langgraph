@echo off
REM 一键初始化：创建虚拟环境并安装依赖（Windows）
REM 用法：双击运行，或在 agent 目录下执行 scripts\setup.bat
chcp 65001 >nul
cd /d "%~dp0.."

if not exist .venv (
  echo === Creating venv ===
  python -m venv .venv
)

echo === Installing dependencies ===
.venv\Scripts\python -m pip install -q -r requirements.txt pytest

echo === Creating data directories ===
if not exist data\evidence mkdir data\evidence

echo.
echo === Setup complete ===
echo Next: run scripts\start_web.bat to launch the web workbench.
pause

@echo off
REM 离线确定性引擎演示：不依赖 LLM，跑通 S0-S8 全流程并输出产出物到 output\（Windows）
chcp 65001 >nul
cd /d "%~dp0.."

REM 优先用项目虚拟环境，没有就退回系统 python（与 start_web.bat 保持一致）
set "PYEXE=python"
if exist .venv\Scripts\python.exe set "PYEXE=.venv\Scripts\python.exe"

%PYEXE% -c "import sys" >nul 2>&1
if errorlevel 1 (
  echo [!] 未找到可用的 Python。请先运行 scripts\setup.bat 创建虚拟环境，
  echo     或确认 python 已在 PATH 中。
  pause
  exit /b 1
)

echo === 离线演示（不调用大模型） ===
echo 解释器: %PYEXE%
echo.

set PYTHONIOENCODING=utf-8
set PYTHONPATH=%CD%
%PYEXE% scripts\run_specialist_check.py
pause

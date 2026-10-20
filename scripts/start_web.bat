@echo off
REM 启动三栏 Web 工作台（Windows）
REM 默认访问地址：http://127.0.0.1:8501 （用环境变量 PORT 可改端口）
chcp 65001 >nul
cd /d "%~dp0.."

REM 优先用项目虚拟环境，没有就退回系统 python。
REM （原脚本硬性要求 .venv，本机未建 venv 时双击直接退出，根本起不来。）
set "PYEXE=python"
if exist .venv\Scripts\python.exe set "PYEXE=.venv\Scripts\python.exe"

%PYEXE% -c "import sys" >nul 2>&1
if errorlevel 1 (
  echo [!] 未找到可用的 Python。请先运行 scripts\setup.bat 创建虚拟环境，
  echo     或确认 python 已在 PATH 中。
  pause
  exit /b 1
)

REM 端口回显：原写法 "on port %PORT%8501" 在 PORT=8080 时会拼成 80808501
set "SHOWN_PORT=8501"
if defined PORT set "SHOWN_PORT=%PORT%"

echo === 内控专项检查工作台 ===
echo 解释器: %PYEXE%
echo 访问地址: http://127.0.0.1:%SHOWN_PORT%
echo 停止服务: 在本窗口按 Ctrl+C
echo.

set PYTHONIOENCODING=utf-8
set PYTHONPATH=%CD%
%PYEXE% -B -m src.specialist_web
pause

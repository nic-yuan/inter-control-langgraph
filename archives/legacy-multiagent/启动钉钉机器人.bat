@echo off
echo ========================================
echo  钉钉合规检查机器人
echo ========================================
echo.

echo 检查 Python 环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python 未安装或未添加到 PATH
    echo 请先安装 Python: https://www.python.org/downloads/
    pause
    exit /b 1
)

echo.
echo 检查依赖...
pip show flask >nul 2>&1
if errorlevel 1 (
    echo 📦 正在安装依赖...
    pip install -r requirements.txt
)

echo.
echo 检查数据库...
python -c "from src.database import init_db; init_db()" 2>nul
if errorlevel 1 (
    echo ⚠️  数据库初始化失败，但继续启动...
)

echo.
echo ========================================
echo  启动钉钉机器人服务...
echo ========================================
echo.
echo 📍 服务地址: http://localhost:5000
echo 📍 Webhook: http://localhost:5000/webhook
echo.
echo 按 Ctrl+C 停止服务
echo ========================================
echo.

python src/dingtalk/webhook_server.py

pause

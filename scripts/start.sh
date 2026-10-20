#!/bin/sh
# Meoo CLI 全栈部署 · 容器启动脚本（真实应用）
cd /code
mkdir -p data/evidence output
# 默认端口与 src/specialist_web.py 一致（8501）。
# 原默认 9000 与 nginx/compose 的 5000、应用默认的 8501 三者互相打架。
export PORT=${PORT:-8501}
export PYTHONPATH=/code
echo "=== start.sh running ic-compliance-agent, PORT=$PORT ===" >&2
exec python -B -m src.specialist_web

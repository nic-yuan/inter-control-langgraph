#!/bin/sh
# Meoo CLI 全栈部署 · 容器启动脚本（真实应用）
cd /code
mkdir -p data/evidence
export PORT=${PORT:-9000}
export PYTHONPATH=/code
echo "=== start.sh running ic-compliance-agent, PORT=$PORT ===" >&2
exec python -B -m src.specialist_web

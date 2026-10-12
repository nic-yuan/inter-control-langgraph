#!/bin/bash
# Meoo CLI 全栈部署 · 构建时脚本
# 在云端构建环境（/code 目录）执行，安装 Python 依赖
set -e

echo "=== Installing Python dependencies ==="
pip install -r requirements.txt --no-cache-dir

echo "=== Creating data directories ==="
mkdir -p data/evidence

echo "=== Setup complete ==="

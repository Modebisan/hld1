#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "============================================"
echo "  本地 AI 工作流可视化 - 红绿灯状态"
echo "============================================"

if ! command -v python3 >/dev/null 2>&1; then
    echo "[错误] 未找到 python3，请先安装 Python 3.8+"
    exit 1
fi

if [ ! -d .venv ]; then
    echo "[1/3] 创建虚拟环境 .venv ..."
    python3 -m venv .venv
fi

echo "[2/3] 安装依赖..."
.venv/bin/pip install -q -r backend/requirements.txt

echo "[3/3] 启动服务（端口 5000）..."
echo
echo "浏览器访问： http://localhost:5000/"
echo "（远程环境把 localhost 换成服务器 IP）"
echo
exec .venv/bin/python backend/app.py

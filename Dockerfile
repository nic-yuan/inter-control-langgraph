FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 三栏 Web 工作台（Flask）。
# 旧版 Dockerfile 会 COPY 已删除的 streamlit_app.py（构建必然失败），
# 且 CMD 指向同样已删除的 src/dingtalk/server.py（启动即崩）。
# 这里改为运行现存的应用入口，并补齐它运行所需的目录。
COPY src/ ./src/
COPY templates/ ./templates/
COPY static/ ./static/
COPY schemas/ ./schemas/
COPY scripts/ ./scripts/

RUN mkdir -p data logs data/evidence output && chmod 777 data logs output

EXPOSE 8501

# 2.2.0：生产用 waitress（多线程 WSGI），不再用 Flask 内置服务器。
# 本机开发不设 WSGI_SERVER 时也会尝试 waitress，未安装则回退 Flask 并打印提示。
ENV PORT=8501
ENV PYTHONPATH=/app
ENV WSGI_SERVER=waitress
ENV WAITRESS_THREADS=4
# 健康检查：走公开的 /healthz，不需要登录（不引入 curl，用镜像内 python 即可）。
# 注意：改 PORT 时必须同步确认这里（shell 形态，会读取 $PORT）。
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8501'), timeout=2)" || exit 1
CMD ["python", "-B", "-m", "src.specialist_web"]

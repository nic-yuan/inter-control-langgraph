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

ENV PORT=8501
ENV PYTHONPATH=/app
CMD ["python", "-B", "-m", "src.specialist_web"]

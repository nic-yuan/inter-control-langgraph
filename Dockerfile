FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY templates/ ./templates/
COPY static/ ./static/
COPY .env.example .env

RUN mkdir -p data logs && chmod 777 data logs

EXPOSE 5000

CMD ["python", "src/dingtalk/server.py"]

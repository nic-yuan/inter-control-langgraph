# 阿里云 Docker 部署指南

## 一、服务器准备

### 1.1 购买阿里云 ECS

推荐配置：
- **实例规格**: 2核4G（生产环境建议4核8G）
- **操作系统**: Ubuntu 22.04 LTS 或 CentOS 8
- **带宽**: 5Mbps 以上
- **存储**: 40GB SSD

### 1.2 安全组配置

需要开放以下端口：

| 端口 | 用途 | 备注 |
|------|------|------|
| 22 | SSH | 仅限特定IP访问 |
| 80 | HTTP | Web服务 |
| 443 | HTTPS | SSL证书 |
| 5000 | 应用 | Flask服务（仅内网） |

### 1.3 连接服务器

```bash
ssh root@你的服务器IP
```

---

## 二、环境安装

### 2.1 安装 Docker

```bash
# Ubuntu 22.04
apt update && apt upgrade -y
apt install -y docker.io docker-compose

# 启动 Docker
systemctl start docker
systemctl enable docker

# 验证安装
docker --version
docker-compose --version
```

### 2.2 安装 Git

```bash
apt install -y git
```

---

## 三、项目部署

### 3.1 克隆项目

```bash
cd /opt
git clone https://your-repo-url/inter-control-langgraph.git
cd inter-control-langgraph
```

### 3.2 配置环境变量

```bash
cp .env.example .env
nano .env
```

填写以下关键配置：

```bash
# 钉钉配置
DINGTALK_CLIENT_ID=你的ClientID
DINGTALK_CLIENT_SECRET=你的ClientSecret
DINGTALK_AGENT_ID=你的AgentID

# 服务器配置（使用你的服务器公网IP）
SERVER_HOST=你的服务器IP:5000

# LLM配置
OPENAI_API_KEY=你的API密钥
OPENAI_API_BASE=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

### 3.3 创建必要目录

```bash
mkdir -p data logs
chmod 777 data logs
```

---

## 四、使用 Docker Compose 部署

### 4.1 创建 docker-compose.yml

```bash
cat > docker-compose.yml << 'EOF'
version: '3.8'

services:
  app:
    build: .
    container_name: compliance-check-app
    restart: always
    ports:
      - "5000:5000"
    volumes:
      - ./data:/app/data
      - ./logs:/app/logs
      - ./.env:/app/.env
    environment:
      - TZ=Asia/Shanghai
    networks:
      - compliance-network

  nginx:
    image: nginx:alpine
    container_name: compliance-nginx
    restart: always
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
      - ./ssl:/etc/nginx/ssl:ro
    depends_on:
      - app
    networks:
      - compliance-network

networks:
  compliance-network:
    driver: bridge
EOF
```

### 4.2 创建 Nginx 配置

```bash
cat > nginx.conf << 'EOF'
events {
    worker_connections 1024;
}

http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;

    upstream app {
        server app:5000;
    }

    server {
        listen 80;
        server_name 你的服务器IP;

        location / {
            proxy_pass http://app;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        }

        location /static/ {
            alias /app/static/;
            expires 30d;
        }

        location /templates/ {
            alias /app/templates/;
        }
    }
}
EOF
```

### 4.3 创建 Dockerfile

```bash
cat > Dockerfile << 'EOF'
FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY src/ ./src/
COPY templates/ ./templates/
COPY static/ ./static/
COPY .env.example .env

# 创建数据目录
RUN mkdir -p data logs && chmod 777 data logs

# 暴露端口
EXPOSE 5000

# 启动命令
CMD ["python", "src/dingtalk/server.py"]
EOF
```

### 4.4 构建和启动

```bash
# 构建镜像
docker-compose build

# 启动服务
docker-compose up -d

# 查看日志
docker-compose logs -f

# 查看服务状态
docker-compose ps
```

---

## 五、钉钉应用配置

### 5.1 在钉钉开放平台创建应用

1. 访问 [钉钉开放平台](https://open.dingtalk.com/)
2. 选择「应用开发」→「企业自建应用」
3. 点击「创建应用」
4. 填写应用信息：
   - 应用名称：合规检查助手
   - 应用描述：内部控制合规检查系统
   - 应用图标：上传图标

### 5.2 获取应用凭证

在应用详情页获取：
- **Client ID**
- **Client Secret**
- **Agent ID**

### 5.3 配置消息接收

1. 在应用「消息推送」配置页面
2. 启用「使用-stream模式接收消息」
3. 填写「消息接收地址」：
   ```
   http://你的服务器IP/webhook
   ```
4. 配置权限：
   - 通讯录「只读访问权限」
   - 消息「给员工发消息」

### 5.4 更新环境变量

```bash
nano .env
```

```bash
DINGTALK_CLIENT_ID=你的ClientID
DINGTALK_CLIENT_SECRET=你的ClientSecret
DINGTALK_AGENT_ID=你的AgentID
SERVER_HOST=你的服务器IP:5000
```

### 5.5 重启服务

```bash
docker-compose restart
```

---

## 六、验证部署

### 6.1 本地测试

在本地浏览器访问：
```
http://你的服务器IP/health
```

应返回：
```json
{"status": "healthy", "service": "dingtalk-compliance-server"}
```

### 6.2 钉钉测试

在钉钉中向机器人发送：
```
帮我检查菜鸟采购管理
```

应收到：
- ✅ 确认消息
- 📋 访谈表单卡片

---

## 七、SSL/HTTPS 配置（可选但推荐）

### 7.1 使用 Let's Encrypt 免费证书

```bash
# 安装 certbot
apt install -y certbot python3-certbot-nginx

# 申请证书（需要域名）
certbot --nginx -d your-domain.com
```

### 7.2 更新 Nginx 配置

```bash
# 更新 nginx.conf 使用 HTTPS
server {
    listen 443 ssl;
    server_name 你的域名;

    ssl_certificate /etc/letsencrypt/live/your-domain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.com/privkey.pem;

    location / {
        proxy_pass http://app:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}

server {
    listen 80;
    server_name 你的域名;
    return 301 https://$server_name$request_uri;
}
```

---

## 八、运维命令

### 8.1 常用命令

```bash
# 启动服务
docker-compose up -d

# 停止服务
docker-compose down

# 重启服务
docker-compose restart

# 查看日志
docker-compose logs -f app

# 进入容器
docker exec -it compliance-check-app /bin/bash

# 更新代码
git pull
docker-compose build
docker-compose up -d
```

### 8.2 备份数据

```bash
# 备份数据库
cp data/compliance_check.db data/backup_$(date +%Y%m%d).db

# 备份整个数据目录
tar -czf backup_$(date +%Y%m%d).tar.gz data/ logs/
```

### 8.3 监控

查看容器状态：
```bash
docker stats
```

查看应用日志：
```bash
docker-compose logs app --tail=100
```

---

## 九、故障排查

### 9.1 常见问题

**Q: 钉钉消息收不到？**
- 检查安全组是否开放端口
- 检查钉钉应用配置的消息接收地址是否正确
- 查看服务日志：`docker-compose logs app`

**Q: 访谈表单打不开？**
- 检查 SERVER_HOST 配置是否正确
- 确认防火墙开放 80 端口

**Q: LLM 调用失败？**
- 检查 OPENAI_API_KEY 是否正确
- 检查服务器能否访问 OpenAI API

### 9.2 日志位置

```bash
# 应用日志
docker-compose logs app

# Nginx 日志
docker-compose logs nginx

# 系统日志
/var/log/nginx/
```

---

## 十、联系支持

如有问题，请联系技术支持团队。

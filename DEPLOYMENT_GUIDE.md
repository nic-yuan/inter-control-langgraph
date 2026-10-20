# 部署指南（Docker Compose + Nginx）

> 当前应用入口是 **Flask 三栏工作台** `src/specialist_web.py`，**默认端口 8501**。
> 描述钉钉机器人、Streamlit 界面、5000 端口的旧部署文档已移至
> `archives/旧文档/`，其涉及的代码在本仓库中已删除。

## 一、端口约定（三者必须一致）

| 位置 | 值 |
|---|---|
| 应用默认（`src/specialist_web.py`） | `int(os.getenv("PORT", "8501"))` |
| `Dockerfile` | `EXPOSE 8501` + `ENV PORT=8501` |
| `docker-compose.yml` | `8501:8501` |
| `nginx.conf` | `server app:8501` |

改端口时四处都要改。**历史上这里散落着 5000 / 8501 / 9000 三个值，是部署失败的直接原因。**

## 二、本地单机部署

```bash
# 1) 准备环境变量
cp .env.example .env     # 至少确认 PORT=8501

# 2) 构建并启动
docker compose up -d --build

# 3) 验证
curl -s http://127.0.0.1:8501/api/status
# 期望：{"langgraph":true,"llm":<bool>,"upload":true}
docker compose logs -f app
```

- `upload:false` 表示文件上传解析不可用——通常是 `pdfplumber` / `openpyxl` 未装上，
  或 `src/collectors/__init__.py` 导入了不存在的模块（该导入被 `try/except`
  静默吞掉，务必看日志）。
- `llm:false` 只是未配置 API Key，确定性引擎照常工作。

## 三、带 Nginx 反代

`docker compose up -d` 会同时启动 `app` 与 `nginx` 两个服务，无需额外参数。

Nginx 监听 80 并反代到 `app:8501`，上传大小上限 50m（检查材料常见几十 MB 的 PDF）。

## 四、生产注意事项

1. **`.env` 不要进镜像层**：compose 里以 `:ro` 挂载，且 `.gitignore` 已排除。
   注意 `.env` 头部若标注"由 meoo cloud pull-env 自动生成"，执行该命令会覆盖你的配置。
2. **目录挂载**：`data/`（含 HITL 检查点数据库）、`output/`、`logs/` 需持久化。
3. **HOST**：容器内需对外可达时设 `HOST=0.0.0.0`，本地开发保持 `127.0.0.1`。
4. **无外网/无 Key 也能跑**：确定性引擎不依赖 LLM，可先部署再补 Key。
5. 换模型后请重跑 `python scripts/llm_live_check.py` 做越权校验。

## 五、健康检查

```bash
curl -s http://127.0.0.1:8501/api/status
docker compose ps
docker compose logs --tail=100 app
```

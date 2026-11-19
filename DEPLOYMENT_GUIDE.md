# 部署指南（Docker Compose + Nginx）

> 当前应用入口是 **Flask 三栏工作台** `src/specialist_web.py`，版本 **2.1.0**，
> **默认只监听本机 `HOST=127.0.0.1`、端口 `PORT=8501`**。
> 描述钉钉机器人、Streamlit 界面、5000 端口的旧部署文档已移至
> `archives/旧文档/`，其涉及的代码在本仓库中已删除。

## 一、端口与监听地址（必须一致）

| 位置 | 值 |
|---|---|
| 应用默认（`src/config.py` 的 `web_port()` / `web_host()`） | `PORT=8501` / `HOST=127.0.0.1` |
| `Dockerfile` | `EXPOSE 8501` + `ENV PORT=8501` |
| `docker-compose.yml` | `8501:8501` |
| `nginx.conf` | `server app:8501` |
| `.env.example` | `PORT=8501` |

改端口时以上几处都要改。**历史上这里散落着 5000 / 8501 / 9000 三个值，是部署失败的直接原因。**

**HOST 安全约束（2.1.0 起强制）**：

1. 容器内必须 `HOST=0.0.0.0`，否则 nginx / 端口映射访问不到应用；
2. 应用在"监听非回环地址但未设置 `WEB_AUTH_PASSWORD`"时会**拒绝启动**（退出码 2）。
   这不是可以绕过的告警——默认 0.0.0.0 且无鉴权等于把案例库暴露给整个内网；
3. 因此容器部署的必填组合是：`HOST=0.0.0.0` **+** `WEB_AUTH_PASSWORD=强口令`。
   只想本机试用时可保留 `127.0.0.1`（此时不需要口令）。

## 二、配置注入：env_file 或 .env 挂载（二选一）

`.env` 由 `src/config.py` 的 `bootstrap()` 在启动时自动加载，**不覆盖已存在的环境变量**
（容器 `environment:` / `env_file:` 注入的值优先于文件内容）。两种注入方式择一即可：

**方式 A（当前仓库 compose 默认）——只读挂载**：

```yaml
    volumes:
      - ./.env:/app/.env:ro          # 应用启动时自动读取 /app/.env
```

**方式 B（等价）——compose 的 env_file**：

```yaml
    env_file:
      - .env                         # Docker 把变量注入容器环境
```

> 两种方式不要与镜像内的 `.env` 混用：`.dockerignore` 已排除 `.env`，镜像里本来就没有它。
> 若同时写了 `env_file` 与 `environment`，同名变量以 `environment` 为准。

关键变量（完整清单与安全默认值见 `RUN.md` §6）：

```bash
HOST=0.0.0.0                 # 容器内必须 0.0.0.0；非回环必须配口令
WEB_AUTH_PASSWORD=<强口令>    # 不设则拒绝以非回环地址启动
WEB_SECRET_KEY=<随机长串>     # 生产固定它，否则每次重启登录态失效
PERSISTENCE_BACKEND=sqlite   # 默认本地；显式 supabase 才上云
LLM_ENABLED=0                # 默认关闭外部模型（材料不出本机）
MAX_UPLOAD_MB=32             # 与 nginx client_max_body_size 32m 对齐
```

## 三、本地单机部署

```bash
# 1) 准备环境变量（.env 已在 .gitignore 中，不会被提交）
cp .env.example .env
#    编辑 .env：至少确认 PORT=8501；容器部署设 HOST=0.0.0.0 + WEB_AUTH_PASSWORD

# 2) 构建并启动（app + nginx）
docker compose up -d --build

# 3) 验证（/healthz 是公开路径，不需要登录）
curl -s http://127.0.0.1:8501/healthz
# 期望：{"ok":true,"version":"2.1.0","persistence":"sqlite",
#        "llm_enabled":false,"auth_enabled":true,"langgraph":true,...}
curl -s http://127.0.0.1:8501/api/status          # 启用登录后需先认证
docker compose logs -f app
```

- `upload:false` 表示文件上传解析不可用——通常是 `pdfplumber` / `openpyxl` 未装上，
  或 `src/collectors/__init__.py` 导入了不存在的模块（该导入被 `try/except`
  静默吞掉，务必看日志）。
- `llm:false` / `llm_enabled:false` 只是未配置 key 或未开启 `LLM_ENABLED`，
  确定性引擎照常工作，报告会披露"外部模型未调用、材料未出本机"。

## 四、带 Nginx 反代

`docker compose up -d` 会同时启动 `app` 与 `nginx` 两个服务，无需额外参数。

Nginx 监听 80 并反代到 `app:8501`，上传上限 `client_max_body_size 32m`
（不得小于 `MAX_UPLOAD_MB=32`；当前两边都是 32，改一处必须同步另一处，
否则会出现"应用说没超限、nginx 先 413"的错位）。

生产建议：

- TLS 终止在 nginx（或前置负载均衡），并且只暴露 80/443；
- 不要把 8501 直接映射到公网；需要从宿主本机调试时可收紧为
  `ports: ["127.0.0.1:8501:8501"]`，外部一律走 nginx；
- 反代超时已设 `proxy_read_timeout 300s`，够 LLM 长任务；启用外部模型时再按需调大。

## 五、健康检查与排障

| 端点 | 是否需登录 | 用途 |
|---|---|---|
| `GET /healthz` | 否（公开） | 容器健康检查：`ok` / `version` / `persistence` / `llm_enabled` / `auth_enabled` / `langgraph` / `uptime_s` |
| `GET /api/status` | 启用登录后需要 | 运行状态：`langgraph` / `upload` / `llm` / `llm_available` / `persistence` / `version` / `max_upload_mb` |

可选的 compose `healthcheck` 片段（加到 `app` 服务下）：

```yaml
    healthcheck:
      test: ["CMD", "python", "-c",
             "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/healthz', timeout=3)"]
      interval: 30s
      timeout: 5s
      retries: 3
```

排障顺序：`/healthz` → `docker compose ps` → `docker compose logs --tail=200 app`。

## 六、数据与备份位置

所有运行期数据都在宿主挂载目录里（容器重建不丢）：

| 路径 | 内容 | 是否必须备份 |
|---|---|---|
| `data/specialist.db` | 案例库（案例/结果/产出物 JSON、证据元数据） | **必须** |
| `data/evidence/` | 上传的证据原件 | **必须** |
| `data/hitl_checkpoints.sqlite` | HITL 人工确认检查点（`HITL_CHECKPOINT_DB` 可改） | 建议 |
| `data/hitl_runs.json` | HITL 运行元数据（`HITL_RUN_META` 可改） | 建议 |
| `logs/llm_calls.jsonl` | LLM 调用审计留痕（>10MB 轮转为 `.1`） | 建议（合规留痕） |
| `output/` | 演示/导出产物 | 可选 |
| `.env` | 配置与密钥 | 单独安全备份，**勿入库/入镜像** |

备份（SQLite 必须停写后再复制，否则可能拿到半截事务）：

```bash
docker compose stop app
tar czf "backup-$(date +%F).tar.gz" data logs output
docker compose start app
```

Windows PowerShell：

```powershell
docker compose stop app
Compress-Archive -Path data,logs,output -DestinationPath "backup-$(Get-Date -Format yyyy-MM-dd).zip"
docker compose start app
```

恢复：停容器 → 解包覆盖 `data/` / `logs/` → 启动 → `curl /healthz` 确认
`version` 与 `persistence` 符合预期。

> 注意：`data/specialist.db` 与 `data/hitl_checkpoints.sqlite` 目前只增不减，
> 长期运行要定期归档/清理（见 `BACKLOG.md` 的容量治理条目）。

## 七、生产注意事项

1. **`.env` 不要进镜像层**：`.dockerignore` / `.gitignore` 均已排除；通过 §二 的
   `env_file` 或只读挂载注入。注意 `.env` 头部若标注"由 meoo cloud pull-env 自动生成"，
   执行该命令会覆盖你的配置。
2. **目录挂载**：`data/`（案例库 + 证据 + HITL 检查点）、`output/`、`logs/` 需持久化，
   已在 compose 中配置。
3. **HOST / 口令**：见 §一；对外部署前先自测"不带 cookie 调 `/api/status` 返回 401"。
4. **无外网/无 Key 也能跑**：确定性引擎不依赖 LLM，可先部署再补 Key；补 Key 后仍需
   `LLM_ENABLED=1` 才会真正调用，并请先确认数据出境授权。
5. **换模型后**请重跑 `python scripts/llm_live_check.py` 做越权校验。
6. **升级流程**：备份 `data/` → 更新代码 → `docker compose up -d --build` →
   `curl /healthz` 核对 `version` → 有 Python 环境时跑 `python scripts/g0_check.py`。

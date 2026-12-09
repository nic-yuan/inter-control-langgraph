# 内控专项检查 Agent 部署指南

> 本文与 `部署说明.md` 分工：客户一页版留在 `部署说明.md`，本文是运维细节。两份原文（`部署说明.md`、旧 `DEPLOYMENT_GUIDE.md`）的冲突处以 `src/config.py`、`Dockerfile`、`docker-compose.yml`、`nginx.conf`、`scripts/` 为准。

> 版本：v2.9.0　应用入口：Flask 三栏工作台 `src/specialist_web.py`　适用：Windows 10/11、macOS、Linux
>
> 阅读方式：**客户/交付** 读 `部署说明.md`；**运维** 从 §1 开始；管理员操作见 `管理员手册.md` 与 `RUN.md`。以下命令除注明外均在仓库根目录执行。

---


---

## §0 一页版（客户视角）

客户交付只需读 **`部署说明.md`**：环境要求、三种安装方式、关键配置、2 分钟自检、备份与升级、安全基线、常见问题，都在那一份里，5 分钟能装起来。

本文（`DEPLOYMENT_GUIDE.md`）从 §1 起写运维细节：端口一致性、配置注入、WSGI 与日志、Docker/Nginx、备份恢复、排障。

### 0.1 已知限制（务必随合同告知客户）

- Docker/waitress 生产形态**本机未实测**，交付前需在目标环境复验。
- 单机单用户/单口令，无账号体系与权限分级。
- AI 增强需客户自备 API key 并自行承担数据出境合规责任。
- 制度库中 COSO/IIA 整理稿的公开分发授权、部分二进制依赖许可待法务确认（见 `THIRD_PARTY_NOTICES.md`）。

---

## §1 端口与监听地址（必须一致）

### 1.1 五处对照

| 位置 | 值 |
|---|---|
| 应用默认（`src/config.py` 的 `web_port()` / `web_host()`） | `PORT=8501` / `HOST=127.0.0.1` |
| `Dockerfile` | `EXPOSE 8501` + `ENV PORT=8501` |
| `docker-compose.yml` | `8501:8501` |
| `nginx.conf` | `server app:8501` |
| `.env.example` | `PORT=8501` |

改端口时以上几处都要改。**历史上这里散落着 5000 / 8501 / 9000 三个值，是部署失败的直接原因。**

描述钉钉机器人、Streamlit 界面、5000 端口的旧部署文档已移至 `archives/旧文档/`，其涉及的代码在本仓库中已删除。

### 1.2 HOST 与容器

容器内必须 `HOST=0.0.0.0`，否则 nginx / 端口映射访问不到应用；只想本机试用时可保留 `127.0.0.1`（此时不需要口令）。非回环监听的口令强制与拒绝启动（退出码 2）见 `部署说明.md` §六 第 1 条，本文不重复展开。

注意：`docker-compose.yml` 未在 `environment` 中固定 `HOST`，容器内实际值取自挂载的 `.env`；本仓库 `.env` 的实际取值未在本文核实〔待核〕，部署时请确认其为 `0.0.0.0`。

---

## §2 配置注入：env_file 或 .env 挂载（二选一）

`.env` 由 `src/config.py` 的 `bootstrap()` 在启动时自动加载，**不覆盖已存在的环境变量**（容器 `environment:` / `env_file:` 注入的值优先于文件内容）。两种注入方式择一即可：

### 2.1 方式 A（当前仓库 compose 默认）——只读挂载

（片段，缩进对应 `services.app`）

```yaml
    volumes:
      - ./.env:/app/.env:ro          # 应用启动时自动读取 /app/.env
```

### 2.2 方式 B（等价）——compose 的 env_file

```yaml
    env_file:
      - .env                         # Docker 把变量注入容器环境
```

### 2.3 注意与关键变量

- 两种方式不要与镜像内的 `.env` 混用：`.dockerignore` 已排除 `.env`，镜像里本来就没有它。
- 若同时写了 `env_file` 与 `environment`，同名变量以 `environment` 为准。
- `.env` 不要进镜像层：`.dockerignore` / `.gitignore` 均已排除。注意 `.env` 头部若标注“由 meoo cloud pull-env 自动生成”，执行该命令会覆盖你的配置。
- 完整清单与安全默认值见 `RUN.md` §6。

```bash
HOST=0.0.0.0                 # 容器内必须 0.0.0.0；非回环必须配口令
WEB_AUTH_PASSWORD=<强口令>    # 不设则拒绝以非回环地址启动
WEB_SECRET_KEY=<随机长串>     # 生产固定它，否则每次重启登录态失效
PERSISTENCE_BACKEND=sqlite   # 默认本地；显式 supabase 才上云
LLM_ENABLED=0                # 默认关闭外部模型（材料不出本机）
MAX_UPLOAD_MB=32             # 与 nginx client_max_body_size 32m 对齐
```

---

## §3 WSGI 服务器与文件日志

### 3.1 生产用 waitress（开发才用 Flask 内置服务器）

Flask 内置服务器单进程、无超时/连接数保护，**只用于开发调试**；生产/容器用 waitress。

| 变量 | 默认 | 行为 |
|---|---|---|
| `WSGI_SERVER` | `waitress` | `waitress` → 用 waitress；`flask` / `dev` / `development` → Flask 内置服务器；**其它非法值** → 打印 `[警告] 未知 WSGI_SERVER=xxx，回退 Flask 开发服务器` 后走 Flask。大小写不敏感 |
| `WAITRESS_THREADS` | `4` | waitress 工作线程数（非法值/0 按 4 处理，负数按 1；仅 `WSGI_SERVER=waitress` 时生效） |

- `Dockerfile` 已设 `ENV WSGI_SERVER=waitress` + `ENV WAITRESS_THREADS=4`；`requirements.txt` 锁定 `waitress==3.0.2`；compose 的 `environment` 里也显式给了这两项。
- 启动时若未安装 waitress → 打印 `[提示] 未安装 waitress（pip install waitress），回退 Flask 开发服务器。` 并**继续启动**（不退出）；镜像内已安装，不受影响。
- WSGI 入口也提供应用工厂 `src.specialist_web:create_app`，要换 gunicorn 等外部服务器时用它。

### 3.2 文件日志与轮转

Web 入口调用 `src/utils/logger.py` 的 `setup_logging_from_env()`：同时输出 stdout 与 UTF-8 轮转文件（`logs/app.log`），目录自动创建，幂等；**脚本入口默认只写 stdout**。完整说明见 `RUN.md` §7，默认值：

```bash
LOG_LEVEL=INFO          # DEBUG/INFO/WARNING/ERROR/CRITICAL
LOG_DIR=logs            # 目录（相对路径按仓库根解析；容器内 /app）
LOG_FILE=logs/app.log   # 文件；绝对路径直接用；只给文件名则落在 LOG_DIR 下
LOG_ROTATE_MB=10        # 单文件阈值（MB，可小数）；<=0 不轮转
LOG_BACKUPS=3           # 保留 app.log.1 ~ app.log.3
LOG_TO_FILE=1           # 0 = 只输出 stdout
```

- 容器内路径 `/app/logs/app.log`；compose 已把宿主 `./logs` 挂载到 `/app/logs`，容器重建不丢。
- 默认轮转上限约 `10MB × (3+1) ≈ 40MB`，不需要 logrotate；写盘失败**静默回退 stdout**。
- LLM 调用审计 `logs/llm_calls.jsonl` 是独立文件（默认开启、10MB 轮转），与 `app.log` 分开。
- 备份时 `logs/` 与 `data/` 一起归档（见 §5.3）。

---

## §4 Docker Compose + Nginx 部署

### 4.1 准备配置

```bash
# 准备环境变量（.env 已在 .gitignore 中，不会被提交）
cp .env.example .env
#    编辑 .env：至少确认 PORT=8501；容器部署设 HOST=0.0.0.0 + WEB_AUTH_PASSWORD
```

### 4.2 构建并启动

`docker compose up -d` 会同时启动 `app` 与 `nginx` 两个服务，无需额外参数；首次构建用：

```bash
docker compose up -d --build
```

### 4.3 验证

```bash
# 验证（/healthz 是公开路径，不需要登录）
curl -s http://127.0.0.1:8501/healthz
# 期望：{"ok":true,"version":"2.9.0","persistence":"sqlite",
#        "llm_enabled":false,"auth_enabled":true,"langgraph":true,...}
curl -s http://127.0.0.1:8501/api/status          # 启用登录后需先认证
docker compose logs -f app
```

- `upload:false` / `llm:false` / `llm_enabled:false` 的含义与处置见 §6.4。
- 2.2.0 起应用日志同时写 stdout 与 `logs/app.log`（容器内 `/app/logs/app.log`，按大小轮转）；`docker compose logs` 看的是 stdout，文件用于容器重建后的事后排查（见 §3.2）。
- 若按本机试用方式未设口令，`/healthz` 的 `auth_enabled` 为 `false`；容器对外部署按 `部署说明.md` §六 / §4.1 设口令后应为 `true`。

### 4.4 Nginx 反代

Nginx 监听 80 并反代到 `app:8501`，上传上限 `client_max_body_size 32m`（不得小于 `MAX_UPLOAD_MB=32`；当前两边都是 32，改一处必须同步另一处，否则会出现“应用说没超限、nginx 先 413”的错位）。

生产建议：

- TLS 终止在 nginx（或前置负载均衡），并且只暴露 80/443；当前仓库 `nginx.conf` 仅监听 80，未内置 TLS 配置，对外部署需自行在前置 LB 或 nginx 增加 443/TLS。
- 不要把 8501 直接映射到公网；需要从宿主本机调试时可收紧为 `ports: ["127.0.0.1:8501:8501"]`，外部一律走 nginx。
- 反代超时已设 `proxy_read_timeout 300s`，够 LLM 长任务；启用外部模型时再按需调大。
- waitress 默认 `WAITRESS_THREADS=4`，与当前 nginx 超时够用；并发明显上升时再调大（未做并发压测，调参前先测）。
- `client_max_body_size 32m` 与 `MAX_UPLOAD_MB=32` 当前等值；含 multipart 开销的 32MB 边界文件是否会被 nginx 先返回 413，未实测〔待核〕。

### 4.5 生产注意事项

1. **口令自测**：对外部署前先自测“不带 cookie 调 `/api/status` 返回 401”（前提是已按 `部署说明.md` §六 设置 `WEB_AUTH_PASSWORD`）。
2. **无外网/无 Key 也能跑**：确定性引擎不依赖 LLM，可先部署再补 Key；补 Key 后仍需 `LLM_ENABLED=1` 才会真正调用，并请先确认数据出境授权。
3. **换模型后**请重跑 `python scripts/llm_live_check.py` 做越权校验。
4. **其余生产项见对应章节**：`.env` 不进镜像见 §2.3；生产 WSGI 见 §3.1；日志轮转见 §3.2；升级流程见 §5.5。

### 4.6 本机未实测声明

> ⚠️ **本机未实测声明（2026-11-19）**：当前交付环境**没有 Docker，也没有安装 waitress**，本指南中「`docker build` / `docker compose up` / nginx 反代 / waitress 实际承载请求 / `HEALTHCHECK` 生效」均为按配置推导，**未在本机真实执行**。请在有 Docker 的机器上按 §4.2/§6.2 复验：`docker compose up -d --build` → `docker compose ps`（healthy）→ `curl /healthz` → 查看 `logs/app.log` 是否生成。

---

## §5 数据、备份与升级

### 5.1 数据位置

所有运行期数据都在宿主挂载目录里（容器重建不丢）；`data/`、`output/`、`logs/` 均已由 compose 挂载到宿主，需持久化：

| 路径 | 内容 | 是否必须备份 |
|---|---|---|
| `data/specialist.db` | 案例库（案例/结果/产出物 JSON、证据元数据） | **必须** |
| `data/evidence/` | 上传的证据原件 | **必须** |
| `data/hitl_checkpoints.sqlite` | HITL 人工确认检查点（`HITL_CHECKPOINT_DB` 可改） | 建议 |
| `data/hitl_runs.json` | HITL 运行元数据（`HITL_RUN_META` 可改） | 建议 |
| `logs/app.log`（含 `app.log.1~3`） | 应用日志（2.2.0 起；stdout 同时输出，按大小轮转） | 建议（排障） |
| `logs/llm_calls.jsonl` | LLM 调用审计留痕（>10MB 轮转为 `.1`） | 建议（合规留痕） |
| `output/` | 演示/导出产物 | 可选 |
| `.env` | 配置与密钥 | 单独安全备份，**勿入库/入镜像** |

### 5.2 应用层备份：`admin.py`（在线，推荐日常）

```bash
python scripts/admin.py backup --out 备份目录
```

`backup` 打包：`data/specialist.db`（SQLite 在线快照）、`data/hitl_runs.json`、`data/evidence/**`、`.env.example`、`manifest.json`；**不打包** `.env`、`data/hitl_checkpoints.sqlite`（可重建）、`logs/`（可再生）。因此它适合日常数据备份，不替代 §5.3 的整包备份。

恢复（`restore` 默认目标是仓库根目录，因目录已存在，只给 `--yes` 会被拒绝；必须指定 `--target <空目录>` 或加 `--force`）：

```bash
# 只校验 manifest 并列出将恢复的文件（不写盘）
python scripts/admin.py restore <zip> --target <空目录>
# 确认写盘
python scripts/admin.py restore <zip> --target <空目录> --yes
# 恢复到仓库根目录（覆盖已存在目录，必须显式 --force）
python scripts/admin.py restore <zip> --target . --force --yes
```

清理与压缩（破坏性操作不加 `--yes` 时一律只演练）：

```bash
python scripts/admin.py cleanup --days 180 --yes
python scripts/admin.py orphans --yes
python scripts/admin.py vacuum --yes
```

### 5.3 文件级整包备份（含日志与 HITL checkpoint）

`admin.py backup` 不含日志与 HITL checkpoint；需要整包时，SQLite 必须停写后再复制，否则可能拿到半截事务。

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

### 5.4 恢复

停容器 → 解包覆盖 `data/` / `logs/` → 启动 → `curl /healthz` 确认 `version` 与 `persistence` 符合预期。恢复前先按 §5.2 或 §5.3 备份当前数据。

### 5.5 升级与容量治理

- **源码/便携包升级**：停服 → 备份 → 替换代码 → `pip install -r requirements.txt` → 启动 → 跑 `部署说明.md` §四 自检。
- **Docker 升级**：备份 `data/` → 更新代码 → `docker compose up -d --build` → `curl /healthz` 核对 `version` → 有 Python 环境时跑 `python scripts/g0_check.py`。
- **容量**：未执行 `vacuum` 时，`data/specialist.db` 与 `data/hitl_checkpoints.sqlite` 的库文件通常只增不减；`cleanup` 删除旧案例后需 `vacuum` 回收空间。长期运行要定期归档/清理（见 `BACKLOG.md` 的容量治理条目）。

---

## §6 健康检查、常见问题与排障

### 6.1 健康检查端点

| 端点 | 是否需登录 | 用途 |
|---|---|---|
| `GET /healthz` | 否（公开） | 容器健康检查：`ok` / `version` / `persistence` / `llm_enabled` / `auth_enabled` / `langgraph` / `uptime_s` |
| `GET /api/status` | 启用登录后需要 | 运行状态：`langgraph` / `upload` / `llm` / `llm_available` / `persistence` / `version` / `max_upload_mb` |

### 6.2 内置健康检查

`Dockerfile`（`HEALTHCHECK`）与 `docker-compose.yml`（`app.healthcheck`）**均已内置**健康检查，探的是公开的 `/healthz`，不需要登录、不依赖 curl（用镜像内 python）。`docker compose ps` 的 STATUS 列应显示 `healthy`（启动后约 10–20s 进入）。等价的 compose 片段如下（供自定义时参考）：

```yaml
    healthcheck:
      test: ["CMD", "python", "-c",
             "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/healthz', timeout=3)"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 20s
```

### 6.3 排障顺序

`/healthz` → `docker compose ps`（healthy?）→ `logs/app.log`（应用日志，2.2.0 起落盘轮转）→ `docker compose logs --tail=200 app`。

### 6.4 常见问题

| 现象 | 处理 |
|---|---|
| 打不开 8501 | 确认进程存活、端口未被占用；看 `logs/app.log` |
| 提示未安装 waitress | 生产建议 `pip install waitress`；未装会自动回退 Flask |
| 外部模型不生效 | 确认 `.env` 的 `LLM_ENABLED=1` 与 key，并重启；页面勾选“允许调用外部大模型” |
| 登录后 401/403 | 未登录或 CSRF token 过期，刷新页面重新登录 |
| 数据恢复后案例数不对 | 恢复前先 `backup`；用 `admin.py restore`（不加 `--yes` 即为演练）校验 manifest 后再落盘 |
| `/healthz` 里 `upload:false` | 通常是 `pdfplumber` / `openpyxl` 未装上，或 `src/collectors/__init__.py` 导入了不存在的模块（该导入被 `try/except` 静默吞掉，务必看日志） |
| `llm:false` / `llm_enabled:false` | 只是未配置 key 或未开启 `LLM_ENABLED`；确定性引擎照常工作，报告会披露“外部模型未调用、材料未出本机” |

# 第三方组件声明（THIRD_PARTY_NOTICES）

**适用版本**：内控专项检查 Agent **2.8.0**（2026-11-20）
**适用对象**：本软件对外交付包及其运行环境

---

## 0. 本文件的地位

1. 本软件（inter-control-langgraph）为**专有软件**，其著作权归 nic-yuan 所有，
   授权条款见仓库根目录 `LICENSE`。
2. 本文件仅用于**如实声明**本软件所依赖的第三方开源组件及其许可证，
   **不构成对任何第三方组件的再授权，也不改变本软件自身的专有属性**。
3. 第三方组件仍适用其各自许可证。若其许可证要求随分发附带许可证文本、
   版权声明或变更说明，交付时应随交付包一并提供。
4. 本软件以**源码 + 依赖清单（`requirements.txt`）**形式交付，依赖由使用方
   通过 pip 从 PyPI 安装；因此各组件许可证文本以实际安装的包内 `LICENSE`
   文件为准。本文件提供的是清单与指引，不替代各组件许可证原文。
5. 下表的**版本**来自本次交付验证环境（Windows / Python 3.13 / pip 解析
   `requirements.txt`）的实际安装结果。直接依赖由 `requirements.txt` 精确锁定；
   传递依赖在 Python 3.11 / Linux 等环境下可能解析出不同版本，
   以实际安装结果为准。

> 维护要求：升级 `requirements.txt` 中任何依赖后，必须同步更新本文件，
> 并复核“§6 待法务确认”中的相关条目。

---

## 1. 直接运行时依赖（由 `requirements.txt` 锁定）

| 组件 | 版本 | 许可证 | 项目主页 | 备注 |
|---|---|---|---|---|
| Flask | 3.1.3 | BSD-3-Clause | https://github.com/pallets/flask | Web 工作台框架 |
| waitress | 3.0.2 | ZPL-2.1 | https://github.com/Pylons/waitress | 生产 WSGI 服务器；**本机验证环境未安装，许可证未从包元数据复核**（见 §6） |
| langgraph | 1.2.15 | MIT | https://github.com/langchain-ai/langgraph | S0–S8 流程编排 |
| langgraph-checkpoint | 4.3.0 | MIT | https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint | 检查点 |
| langgraph-checkpoint-sqlite | 3.1.2 | MIT | https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint-sqlite | HITL 检查点持久化 |
| langchain-core | 1.6.10 | MIT | https://github.com/langchain-ai/langchain | LLM 抽象层 |
| openai | 3.29.0 | Apache-2.0 | https://github.com/openai/openai-python | 调用 OpenAI 兼容接口（DeepSeek）；**注意：该包历史版本曾为 MIT，升级/降级须复核** |
| jsonschema | 4.26.0 | MIT | https://github.com/python-jsonschema/jsonschema | Schema 契约校验 |
| python-docx | 1.2.0 | MIT | https://github.com/python-openxml/python-docx | Word 导出 |
| openpyxl | 3.1.5 | MIT | https://foss.heptapod.net/openpyxl/openpyxl | Excel 读写 |
| pdfplumber | 0.11.10 | MIT | https://github.com/jsvine/pdfplumber | PDF 文本提取 |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests | HTTP 客户端（Supabase 可选后端等） |

## 2. 传递依赖（运行时闭包，经上述直接依赖引入）

> 以下版本为本次验证环境的解析结果；由 pip 自动安装，不直接出现在 `requirements.txt` 中。

| 组件 | 版本 | 许可证 | 上游源码 |
|---|---|---|---|
| aiosqlite | 0.22.1 | MIT | https://github.com/omnilib/aiosqlite |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anyio | 4.15.1 | MIT | https://github.com/agronholm/anyio |
| attrs | 26.1.0 | MIT | https://github.com/python-attrs/attrs |
| blinker | 1.9.0 | MIT | https://github.com/pallets-eco/blinker |
| certifi | 2026.6.17 | MPL-2.0 | https://github.com/certifi/python-certifi |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| charset-normalizer | 3.4.9 | MIT | https://github.com/jawah/charset_normalizer |
| click | 8.5.0 | BSD-3-Clause | https://github.com/pallets/click |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| distro | 1.9.0 | Apache-2.0 | https://github.com/python-distro/distro |
| et-xmlfile | 2.0.0 | MIT | https://foss.heptapod.net/openpyxl/et_xmlfile |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| httpcore | 1.0.9 | BSD-3-Clause | https://github.com/encode/httpcore |
| httpcore2 | 2.13.1 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| httpx | 0.28.1 | BSD-3-Clause | https://github.com/encode/httpx |
| httpx2 | 2.13.1 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| idna | 3.18 | BSD-3-Clause | https://github.com/kjd/idna |
| itsdangerous | 2.2.0 | BSD-3-Clause | https://github.com/pallets/itsdangerous |
| Jinja2 | 3.1.6 | BSD-3-Clause | https://github.com/pallets/jinja |
| jiter | 0.17.0 | MIT | https://github.com/pydantic/jiter |
| jsonpatch | 1.35 | BSD-3-Clause | https://github.com/stefankoegl/python-json-patch |
| jsonpointer | 3.2.1 | BSD-3-Clause | https://github.com/stefankoegl/python-json-pointer |
| jsonschema-specifications | 2025.9.1 | MIT | https://github.com/python-jsonschema/jsonschema-specifications |
| langchain-protocol | 0.0.19 | MIT | https://github.com/langchain-ai/agent-protocol |
| langgraph-prebuilt | 1.1.0 | MIT | https://github.com/langchain-ai/langgraph/tree/main/libs/prebuilt |
| langgraph-sdk | 0.4.7 | MIT | https://github.com/langchain-ai/langgraph/tree/main/libs/sdk-py |
| langsmith | 0.14.8 | MIT | https://github.com/langchain-ai/langsmith-sdk |
| lxml | 6.1.1 | BSD-3-Clause | https://github.com/lxml/lxml |
| MarkupSafe | 3.0.4 | BSD-3-Clause | https://github.com/pallets/markupsafe |
| orjson | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) | https://github.com/ijl/orjson |
| ormsgpack | 1.12.2 | Apache-2.0 OR MIT | https://github.com/ormsgpack/ormsgpack |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pdfminer.six | 20260107 | MIT | https://github.com/pdfminer/pdfminer.six |
| Pillow | 12.3.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| pydantic | 2.14.1 | MIT | https://github.com/pydantic/pydantic |
| pydantic-core | 2.50.1 | MIT | https://github.com/pydantic/pydantic/tree/main/pydantic-core |
| pypdfium2 | 5.14.0 | BSD-3-Clause / Apache-2.0 / 依赖许可（见 §6） | https://github.com/pypdfium2-team/pypdfium2 |
| PyYAML | 6.0.3 | MIT | https://pyyaml.org/ |
| referencing | 0.37.0 | MIT | https://github.com/python-jsonschema/referencing |
| requests-toolbelt | 1.0.0 | Apache-2.0 | https://github.com/requests/toolbelt |
| rpds-py | 2026.9.1 | MIT | https://github.com/crate-py/rpds |
| sniffio | 1.3.1 | MIT OR Apache-2.0 | https://github.com/python-trio/sniffio |
| sqlite-vec | 0.1.9 | MIT / Apache-2.0（声明不一致，见 §6） | https://github.com/asg017/sqlite-vec |
| tenacity | 9.2.1 | Apache-2.0 | https://github.com/jd/tenacity |
| truststore | 0.10.5 | MIT | https://github.com/sethmlarson/truststore |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| typing-inspection | 0.4.4 | MIT | https://github.com/pydantic/typing-inspection |
| urllib3 | 2.7.0 | MIT | https://github.com/urllib3/urllib3 |
| uuid-utils | 0.17.1 | BSD-3-Clause | https://github.com/aminalaee/uuid-utils |
| websockets | 16.1.1 | BSD-3-Clause | https://github.com/python-websockets/websockets |
| Werkzeug | 3.1.9 | BSD-3-Clause | https://github.com/pallets/werkzeug |
| xxhash | 4.0.1 | BSD-2-Clause | https://github.com/ifduyue/python-xxhash |
| zstandard | 0.25.0 | BSD-3-Clause | https://github.com/indygreg/python-zstandard |

## 3. 开发 / 测试期依赖（不随运行时使用）

| 组件 | 版本 | 许可证 | 上游源码 |
|---|---|---|---|
| pytest | 9.1.1 | MIT | https://github.com/pytest-dev/pytest |
| iniconfig | 2.3.1 | MIT | https://github.com/pytest-dev/iniconfig |
| pluggy | 1.6.0 | MIT | https://github.com/pytest-dev/pluggy |
| Pygments | 2.21.0 | BSD-2-Clause | https://github.com/pygments/pygments |
| colorama | 0.4.6 | BSD-3-Clause | https://github.com/tartley/colorama |

> 说明：`pytest` 出现在 `requirements.txt` 的“测试”分组中，便于交付方自检；
> 生产部署若不需要自检，可不安装该分组，但**建议保留**以便复跑验收用例。

## 4. 运行平台组件（随交付形态而定）

| 组件 | 版本 | 许可证 | 说明 |
|---|---|---|---|
| CPython | 3.11 / 3.13 | PSF-2.0 | 解释器本身；若以“便携运行包”交付并捆绑 Python，需随附 PSF 许可证文本 |
| SQLite | 随 Python 自带 | Public Domain | 内嵌数据库引擎 |
| Debian 基础镜像（若以 Docker 镜像交付） | python:3.11-slim | 各系统包各自许可 | **待交付形态确定后补**：需生成镜像内 Debian 系统包清单（见 §6） |

## 5. 制度库与外部内容（非软件组件，单列声明）

本软件随附的 `src/knowledge/regulations/docs/` 含 **36 份**制度/准则条目，
来源包括财政部等官方公开渠道（《企业内部控制基本规范》《企业内部控制应用指引》等），
以及 **COSO 框架、IIA 全球内部审计标准等受著作权保护的框架文本的整理稿/摘编**。

- 法规、准则原文的著作权归各自发布机构；本软件中的文件为**结构化整理与摘要**，
  用于检索、引用与依据回溯，**不是官方原文的替代品，也不代表官方立场**。
- **对外公开分发前须确认再分发与署名方式**（见 §6）。企业内部使用场景下，
  使用方应自行确认其引用范围符合所在组织的合规要求。

## 6. 待法务确认 / 待补清单

| # | 事项 | 当前状态 | 建议动作 |
|---|---|---|---|
| 1 | waitress 3.0.2 许可证 | 上游声明 ZPL-2.1；本机验证环境未安装，未从包元数据复核 | 在交付镜像 `pip install -r requirements.txt` 后，从 `dist-info` 复核并留存许可证文本 |
| 2 | pypdfium2 / PDFium 二进制 | 包元数据为 “BSD-3-Clause, Apache-2.0, dependency licenses”；其内置 PDFium 含第三方许可 | **待法务确认**：若交付包/镜像会再分发该二进制，需随附 PDFium 的完整第三方许可清单 |
| 3 | sqlite-vec 0.1.9 | 元数据许可证声明为 “MIT License, Apache License 2.0”，且上游主页字段异常 | **待法务确认**：确认实际许可证，并确认在本软件中的使用方式 |
| 4 | cryptography 50.0.2 捆绑的 OpenSSL | 包本身 Apache-2.0 OR BSD-3-Clause，wheel 内含 OpenSSL 二进制 | **待法务确认**：若交付镜像再分发，需随附 OpenSSL 许可证文本 |
| 5 | 制度库中的 COSO / IIA 整理稿 | 已标注来源，属受版权保护框架的整理/摘编 | **待法务确认**：公开分发与商业交付的引用范围、署名与授权方式 |
| 6 | Docker 基础镜像内的 Debian 系统包 | 未生成清单（本机无 Docker，镜像构建未实测） | 待镜像构建后，生成并随附镜像内包许可清单 |
| 7 | 字体/图标/前端库 | 当前仅内联 CSS/JS，无第三方前端库与字体文件 | 若后续引入，须补登本文件 |
| 8 | 外部模型服务条款 | 本软件不转售模型服务，仅调用用户自配的 API | 交付时向客户提示其与 DeepSeek 等服务商之间的条款与数据出境责任 |

## 7. 如何复核（交付方自检）

```bash
# 1) 安装锁定依赖
python -m pip install -r requirements.txt

# 2) 逐包打印许可证（需 Python 3.8+）
python - <<'PY'
import importlib.metadata as md
for dist in md.distributions():
    p = dist.metadata.get("Name")
    m = dist.metadata
    lic = m.get("License-Expression") or m.get("License") or \
          ", ".join(c for c in (m.get_all("Classifier") or []) if c.startswith("License ::"))
    print(f"{p}=={dist.version}\t{lic}")
PY
```

如发现本文件与实际安装结果不一致，**以实际安装包内的 LICENSE 文件为准**，
并同步更新本文件与 §6。

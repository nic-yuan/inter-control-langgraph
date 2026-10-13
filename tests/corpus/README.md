# 测试语料说明

> 建立时间：2026-10-13（W2）
> 驱动方式：`tests/test_w2_corpus.py` 读 `deterministic.jsonl` 参数化执行

---

## 一、为什么不直接搬版本 C 的 58 题 / 42 例

版本 C（`alibaba-internal-control-skill`）的语料**整体绑定菜鸟物流 / 淘宝闪购 / 商品合规的业务参数**：

- 分类码体系（CAT-01-04 虚假签收、CAT-03-02 过期变质）
- 业务阈值（破损率 0.85%、大促放宽 30%、冷链 4 小时）
- 领域概念（蓝帽标识、GB 28050、跨境商品备案）

这些参数与内控审计域**无关**。照搬等于把错误的业务参数注入本产品——正是《整合设计方案 v1》风险登记中
「C 的业务参数误带入专项检查域」那一条。

因此本语料的做法是：**只迁移规则内核，业务参数全部替换为内控审计域的**，
并在每条用例的 `source` 字段标注内核出处。

`test_w2_corpus.py::TestCorpusIntegrity::test_no_raw_business_params_from_source_domain`
会扫描语料，一旦出现源域词汇（菜鸟 / 闪购 / CAT-01 / 蓝帽 / 极兔 / 驿站 …）立即失败。

---

## 二、迁移内核清单

| 源 | 规则内核 | 落到本产品 |
|---|---|---|
| C:EC-06 / T-35 / T-51 | 信息不足不得强行分类，须输出 insufficient | `insufficient` 契约 + 最小信息集 |
| C:EC-13 / T-15 | 数据不足维度标记 `data_insufficient`，不得用默认值凑数 | `risk_scoring` 覆盖率 + 置信度收紧 |
| C:EC-14/16/20/23 | 场景化阈值调整须披露 | `Adjustment` 逐条进 caveats |
| C:EC-15 | 系统故障导致的异常值须剔除 | `drop_outliers`（IQR） |
| C:EC-22 / T-50 / EC-37 | 多问题并存取最高等级，其余为从重情节 | `disposition.decide` |
| C:EC-35 | 屡犯历史系数累加 | `history_coefficient`（上限 1.5） |
| C:EC-36 | 不可抗力减轻 | 主观系数 0.5 |
| C:EC-38 | 整改后减轻 | `RECTIFICATION_RELIEF` 0.8 |
| C:EC-39 | 单点异常不得拉高指数 | 时间窗中位数平滑 |
| C:EC-40 | 多维度中等风险叠加应告警 | ≥3 子指数落关注区间即告警 |
| C:EC-41 | 数据延迟须披露 | `staleness_hours > 4` |
| C:EC-04 | 重复项关联原单 | `duplicate_of` 字段 |
| C:EC-29 | 规则缺失转人工 | `reason=超出知识库范围` + `requires_human_review` |
| C:EC-32/34 | 口径差异、数据截止时间须说明 | `caveats` / `data_freshness` |
| C:3.1/3.2 | insufficient / partial 输出契约 | `src/guardrails/contracts.py` |
| C《信息不足处理指南》1.2 | 三条禁止行为 | `src/guardrails/redlines.py` |
| D:Q1-1 ~ Q1-6 | 拒绝回答清单 | `refusal.REFUSAL_RULES` |
| D:Q2-1 ~ Q2-5 | 拿不准清单 | `refusal.UNCERTAINTY_RULES` |
| D:Q4 | 人工确认节点处理 | `requires_human_review` + HITL（W0 已建） |
| D:Resolver | 四条护栏声明 | `policy.GUARDRAILS_STATEMENT` |

**未迁移**（与内控域无对应关系）：投诉分类码体系、物流轨迹异常类型、商品合规检查项、
月报文案模板、品类×法规矩阵、规则更新 SOP。

---

## 三、文件构成

| 文件 | 条目 | 用途 |
|---|---|---|
| `deterministic.jsonl` | 45 | 确定性可断言，**进 CI**。按 `group` 分派：redline 14 / score 6 / disposition 6 / index 5 / refusal 9 / contract 5 |
| `semantic.jsonl` | 12 | 需 LLM 或人工评判，**不进 CI 门槛**，手动跑基线 |
| `runner.py` | — | 执行器：把用例跑成观测值，断言交给 pytest；`run_all()` 供 W3 前后对比落档 |

### deterministic.jsonl 字段

```json
{
  "id": "R1-01",
  "group": "redline",              // redline/score/disposition/index/refusal/contract
  "desc": "用例说明",
  "source": "C:EC-29 / D:Q1-1 / 内控域新编",   // 必填，来源不可为空
  "payload": {...},                // group=redline 时为待检输出
  "args":   {...},                 // 其余 group 为函数入参
  "expect": {...}                  // 期望观测值
}
```

---

## 四、W3 前后对比基线

```bash
"C:/Users/espre/.workbuddy/binaries/python/envs/default/Scripts/python.exe" -m pytest tests -q
```

W2 完成时基线：**51 passed + 1 skipped**（W0/W1）+ 语料 16 方法 / 59 subtest。
W3 接入 ARS 安全层后重跑，幻觉率/合规率不得退化。

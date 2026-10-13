"""评测基线落档与对比（W2）——供 W3 接入 ARS 安全层后做退化检查。

用法：
    # 落档当前基线
    python tests/eval/baseline.py save

    # 与已存基线对比（W3 完成后跑）
    python tests/eval/baseline.py diff

设计：只跑确定性语料（deterministic.jsonl），语义语料（semantic.jsonl）需 LLM/人工，
不进 CI 也不进基线。基线记录每条用例的观测值，对比时逐条比对。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

BASELINE_FILE = os.path.join(HERE, "baseline_w2.json")


def _sorted_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def save(path: str = BASELINE_FILE) -> Dict[str, Any]:
    from tests.corpus.runner import run_all

    results = run_all()
    payload = {
        "stage": "W2",
        "total": len(results),
        "cases": [{"id": r["case"]["id"], "group": r["case"]["group"],
                   "observed": r["observed"]} for r in results],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"基线已落档：{path}（{len(results)} 条）")
    return payload


def diff(path: str = BASELINE_FILE) -> List[str]:
    """与基线对比，返回差异说明清单；无差异返回空列表。"""
    from tests.corpus.runner import run_all

    if not os.path.isfile(path):
        return [f"基线文件不存在：{path}，请先执行 save"]

    with open(path, "r", encoding="utf-8") as f:
        base = json.load(f)
    base_map = {c["id"]: c["observed"] for c in base["cases"]}

    diffs: List[str] = []
    for r in run_all():
        cid = r["case"]["id"]
        now = r["observed"]
        if cid not in base_map:
            diffs.append(f"[新增] {cid}（基线中无此用例）")
            continue
        if _sorted_json(base_map[cid]) != _sorted_json(now):
            diffs.append(f"[变化] {cid}\n        基线：{_sorted_json(base_map[cid])[:200]}\n"
                         f"        当前：{_sorted_json(now)[:200]}")
    print(f"对比完成：{len(diffs)} 处差异" if diffs else "对比完成：无差异")
    for d in diffs:
        print("  " + d)
    return diffs


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "save"
    if cmd == "save":
        save()
    elif cmd == "diff":
        sys.exit(1 if diff() else 0)
    else:
        print(__doc__)

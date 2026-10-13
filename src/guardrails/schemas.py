"""Schema 加载与校验（W2）。

统一 schemas/ 目录下全部 draft-07 契约。设计要点：
- 所有 Schema 声明 additionalProperties: false，未声明字段一律拒绝，防止 LLM 私自扩字段绕过校验。
- $ref 在加载时就地内联展开，不依赖 referencing/RefResolver 的版本差异，离线可跑。
"""
from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, List, Tuple

from jsonschema import Draft7Validator

SCHEMA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "schemas")
SCHEMA_DIR = os.path.normpath(SCHEMA_DIR)

_CACHE: Dict[str, Dict[str, Any]] = {}
_EXPANDED: Dict[str, Dict[str, Any]] = {}


SUFFIX = ".schema.json"


def list_schemas() -> List[str]:
    """返回 schemas/ 下可用的 Schema 名（不含 .schema.json 后缀）。"""
    if not os.path.isdir(SCHEMA_DIR):
        return []
    return sorted(f[:-len(SUFFIX)] for f in os.listdir(SCHEMA_DIR) if f.endswith(SUFFIX))


def load_schema(name: str, expand_refs: bool = True) -> Dict[str, Any]:
    """按名加载 Schema。name 可带或不带 .schema.json 后缀。"""
    key = name[:-len(SUFFIX)] if name.endswith(SUFFIX) else name
    bucket = _EXPANDED if expand_refs else _CACHE
    if key in bucket:
        return bucket[key]
    path = os.path.join(SCHEMA_DIR, key + SUFFIX)
    if not os.path.isfile(path):
        raise KeyError(f"未找到 Schema：{key}（目录：{SCHEMA_DIR}）")
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    _CACHE[key] = raw
    if expand_refs:
        # store 的键用文件名全称，与 Schema 内 $ref 的字面量保持一致
        store = {n + SUFFIX: _load_raw(n) for n in list_schemas()}
        raw = _inline_refs(raw, store)
        _EXPANDED[key] = raw
    return raw


def _load_raw(name: str) -> Dict[str, Any]:
    if name in _CACHE:
        return _CACHE[name]
    with open(os.path.join(SCHEMA_DIR, name + SUFFIX), "r", encoding="utf-8") as f:
        s = json.load(f)
    _CACHE[name] = s
    return s


def _inline_refs(node: Any, store: Dict[str, Dict[str, Any]], depth: int = 0) -> Any:
    """把 {"$ref": "xxx.schema.json"} 就地替换为被引用 Schema 本体。"""
    if depth > 12:
        return node
    if isinstance(node, list):
        return [_inline_refs(v, store, depth + 1) for v in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref in store:
        merged = copy.deepcopy(store[ref])
        merged.update({k: v for k, v in node.items() if k != "$ref"})
        return _inline_refs(merged, store, depth + 1)
    return {k: _inline_refs(v, store, depth + 1) for k, v in node.items()}


def validate_output(payload: Dict[str, Any], output_type: str = "") -> Tuple[bool, List[str]]:
    """校验一份输出是否符合契约。

    Args:
        payload: 待校验的输出字典
        output_type: 显式指定 Schema；留空时读取 payload["output_type"]
    Returns:
        (是否通过, 错误清单)。错误已排序，便于断言。
    """
    if not isinstance(payload, dict):
        return False, ["payload 必须为 object"]
    name = output_type or payload.get("output_type") or ""
    if not name:
        return False, ["缺少 output_type，无法确定用哪份 Schema 校验"]
    try:
        schema = load_schema(name)
    except KeyError as e:
        return False, [str(e)]
    validator = Draft7Validator(schema)
    errors = []
    for err in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
        loc = "/".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")
    return (not errors), errors


def validate_and_raise(payload: Dict[str, Any], output_type: str = "") -> None:
    """校验失败直接抛错，用于节点出口硬闸门。"""
    ok, errors = validate_output(payload, output_type)
    if not ok:
        raise ValueError("输出未通过 Schema 校验：\n  - " + "\n  - ".join(errors))

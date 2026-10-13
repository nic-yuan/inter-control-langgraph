import os
from typing import Optional
from dotenv import load_dotenv
from langchain_core.callbacks import BaseCallbackHandler

load_dotenv()

_MODEL_RATES = {
    "deepseek-chat": {"input": 0.00014, "output": 0.00028},
    "deepseek-reasoner": {"input": 0.00055, "output": 0.00219},
    "gpt-4o-mini": {"input": 0.00015, "output": 0.00060},
}


class _CostCallbackHandler(BaseCallbackHandler):
    def __init__(self):
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cost = 0.0
        self.call_count = 0
        self.model_name = "unknown"

    def on_llm_start(self, serialized, prompts, **kwargs):
        self.model_name = serialized.get("kwargs", {}).get("model", "unknown")

    def on_llm_end(self, response, **kwargs):
        for gen in response.generations:
            for g in gen:
                if hasattr(g, "generation_info") and g.generation_info:
                    info = g.generation_info
                    input_tokens = info.get("usage", {}).get("prompt_tokens", 0)
                    output_tokens = info.get("usage", {}).get("completion_tokens", 0)
                    if not input_tokens and "token_usage" in info:
                        input_tokens = info["token_usage"].get("prompt_tokens", 0)
                        output_tokens = info["token_usage"].get("completion_tokens", 0)
                    if input_tokens or output_tokens:
                        self.call_count += 1
                        self.total_input_tokens += input_tokens
                        self.total_output_tokens += output_tokens
                        rates = _MODEL_RATES.get(self.model_name, {"input": 0.0, "output": 0.0})
                        cost = (input_tokens / 1000 * rates["input"] +
                                output_tokens / 1000 * rates["output"])
                        self.total_cost += cost
                        break


_cost_handler = _CostCallbackHandler()


def get_llm(provider: str = None):
    if provider is None:
        provider = os.getenv("LLM_PROVIDER", "deepseek")

    if provider == "deepseek":
        from langchain_openai import ChatOpenAI

        api_key = os.getenv("DEEPSEEK_API_KEY")
        model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

        return ChatOpenAI(
            model=model,
            api_key=api_key,
            base_url="https://api.deepseek.com",
            temperature=0,
            callbacks=[_cost_handler],
        )

    elif provider == "openai":
        from langchain_openai import ChatOpenAI

        api_key = os.getenv("OPENAI_API_KEY")
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

        return ChatOpenAI(
            model=model,
            api_key=api_key,
            temperature=0,
            callbacks=[_cost_handler],
        )

    else:
        raise ValueError(f"不支持的LLM Provider: {provider}")


def get_default_llm():
    return get_llm("deepseek")


def get_cost_summary(min_cost: float = 0.001) -> str:
    if _cost_handler.call_count == 0:
        return ""

    parts = [
        f"LLM 调用统计: {_cost_handler.call_count} 次",
        f"输入 Token: {_cost_handler.total_input_tokens:,}",
        f"输出 Token: {_cost_handler.total_output_tokens:,}",
        f"总 Token: {_cost_handler.total_input_tokens + _cost_handler.total_output_tokens:,}",
    ]
    if _cost_handler.total_cost >= min_cost:
        parts.append(f"估算成本: ${_cost_handler.total_cost:.4f}")
    return " | ".join(parts)

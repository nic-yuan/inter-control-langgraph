"""
容错和降级策略模块

为所有Agent节点提供统一的错误处理、重试和降级能力。
"""

import time
import logging
import functools
from typing import Callable, Any

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """熔断器 - 防止连续失败导致资源浪费"""

    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 60.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._failure_count = 0
        self._last_failure_time = 0.0
        self._state = "closed"

    def call(self, func: Callable, *args, **kwargs) -> Any:
        if self._state == "open":
            if time.time() - self._last_failure_time > self.recovery_timeout:
                self._state = "half-open"
            else:
                raise RuntimeError(f"熔断器开启，拒绝请求（失败{self._failure_count}次）")

        try:
            result = func(*args, **kwargs)
            if self._state == "half-open":
                self._state = "closed"
                self._failure_count = 0
            return result
        except Exception as e:
            self._failure_count += 1
            self._last_failure_time = time.time()
            if self._failure_count >= self.failure_threshold:
                self._state = "open"
            raise


class AgentWithFallback:
    """带降级策略的Agent包装器

    执行链路：
    1. 尝试主逻辑（调用LLM）
    2. 如果主逻辑失败，尝试降级（规则引擎/静态数据）
    3. 如果降级也失败，返回安全的默认值
    """

    def __init__(self, name: str, primary_func: Callable, fallback_func: Callable = None,
                 default_value: Any = None, max_retries: int = 3, use_circuit_breaker: bool = False):
        self.name = name
        self.primary_func = primary_func
        self.fallback_func = fallback_func
        self.default_value = default_value
        self.max_retries = max_retries
        self._circuit_breaker = CircuitBreaker() if use_circuit_breaker else None

    def execute(self, *args, **kwargs) -> Any:
        last_error = None

        for attempt in range(self.max_retries):
            try:
                if self._circuit_breaker:
                    return self._circuit_breaker.call(self.primary_func, *args, **kwargs)
                else:
                    return self.primary_func(*args, **kwargs)
            except Exception as e:
                last_error = e
                logger.warning(f"[{self.name}] 第{attempt+1}次尝试失败: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(1 * (attempt + 1))

        logger.error(f"[{self.name}] 主逻辑{self.max_retries}次尝试均失败")

        if self.fallback_func:
            try:
                logger.info(f"[{self.name}] 执行降级逻辑")
                return self.fallback_func(*args, **kwargs)
            except Exception as fallback_error:
                logger.error(f"[{self.name}] 降级逻辑也失败: {fallback_error}")

        logger.warning(f"[{self.name}] 返回默认值")
        return self.default_value


def with_fault_tolerance(name: str = None, max_retries: int = 3, default_value: Any = None):
    """装饰器：为Agent节点函数添加容错能力"""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            agent_name = name or func.__name__
            last_error = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_error = e
                    logger.warning(f"[{agent_name}] 第{attempt+1}/{max_retries}次失败: {e}")
                    if attempt < max_retries - 1:
                        time.sleep(1 * (attempt + 1))
            logger.error(f"[{agent_name}] {max_retries}次重试均失败")
            if default_value is not None:
                return default_value
            raise last_error
        return wrapper
    return decorator

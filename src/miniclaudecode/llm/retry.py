"""指数退避 + 抖动重试."""

import asyncio
import random
from collections.abc import Callable, Awaitable
from typing import TypeVar

from ..utils.logging import get_logger

logger = get_logger()

T = TypeVar("T")

# 可重试 HTTP 状态码
RETRYABLE_STATUS: set[int] = {429, 500, 502, 503, 504}
# 不可重试异常类型 (示例)
NON_RETRYABLE_ERRORS: tuple[type[BaseException], ...] = (ValueError, TypeError)


class RetryExhaustedError(Exception):
    """重试耗尽."""


def should_retry(exc: Exception) -> bool:
    """判断是否应重试."""
    status = getattr(exc, "status_code", None)
    if status is not None:
        return status in RETRYABLE_STATUS
    # 连接类错误可重试
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    # 网络层错误 (httpx)
    if exc.__class__.__name__.startswith("HTTPStatus") or exc.__class__.__name__ == "ReadTimeout":
        return True
    return False


def jittered_backoff(
    attempt: int,
    base: float = 1.0,
    max_delay: float = 60.0,
    jitter: float = 0.3,
) -> float:
    """计算退避延迟: delay = min(base * 2^attempt, max) * (1 ± jitter)."""
    delay = min(base * (2 ** attempt), max_delay)
    jitter_amount = delay * jitter * (random.random() * 2 - 1)
    return delay + jitter_amount


async def with_retry(
    fn: Callable[[], Awaitable[T]],
    max_attempts: int = 3,
    base: float = 1.0,
    max_delay: float = 60.0,
) -> T:
    """带指数退避 + 抖动的重试执行."""
    last_error: Exception | None = None

    for attempt in range(max_attempts):
        try:
            return await fn()
        except NON_RETRYABLE_ERRORS:
            raise
        except Exception as exc:
            last_error = exc
            if not should_retry(exc) or attempt == max_attempts - 1:
                raise

            delay = jittered_backoff(attempt, base, max_delay)
            logger.warning(
                f"LLM call failed (attempt {attempt + 1}/{max_attempts}): {exc}. "
                f"Retrying in {delay:.1f}s"
            )
            await asyncio.sleep(delay)

    raise RetryExhaustedError(f"Retries exhausted. Last error: {last_error}")

"""轻量滑动窗口限流器（协议 5.5：触发限流返回 HTTP 429 + code=1004）。"""

from __future__ import annotations

import time
from collections import deque


class SlidingWindowLimiter:
    """按 key（IP 或 token）限制每 60 秒最大请求数。"""

    def __init__(self, limit_per_minute: int = 120) -> None:
        self.limit = max(0, int(limit_per_minute))
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        """返回 (是否放行, 建议重试秒数)。limit <= 0 时不限流。"""
        if self.limit <= 0:
            return True, 0

        now_ts = time.monotonic()
        cutoff = now_ts - 60.0
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = deque()
            self._buckets[key] = bucket

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self.limit:
            retry_after = max(1, int(bucket[0] + 60.0 - now_ts) + 1)
            return False, retry_after

        bucket.append(now_ts)
        return True, 0

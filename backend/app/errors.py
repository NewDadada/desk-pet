"""统一业务异常：路由里只管 raise，信封由 main.py 的异常处理器拼。"""

from __future__ import annotations


class ApiError(Exception):
    def __init__(self, code: int, http_status: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.message = message

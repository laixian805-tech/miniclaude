"""结构化日志 — Windows GBK 编码兼容."""

import logging
import os
import sys

from rich.console import Console
from rich.logging import RichHandler

# Windows 终端 GBK 编码无法处理 emoji → 强制 UTF-8 输出
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

console = Console()


def setup_logging(level: str = "INFO") -> logging.Logger:
    """初始化结构化日志."""
    logger = logging.getLogger("mcc")
    logger.setLevel(getattr(logging, level.upper()))

    if not logger.handlers:
        handler = RichHandler(
            console=console,
            show_time=False,
            show_path=False,
            markup=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)

    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger("mcc")

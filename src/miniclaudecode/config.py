"""全局配置管理 (Pydantic Settings + .env 文件).

配置优先级 (从高到低):
  1. 环境变量 (MCC_LLM_API_KEY, MCC_LLM_MODEL, ...)
  2. 项目根目录 .env 文件
  3. 代码默认值 (不包含任何真实 key)
"""

import os
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMProvider(str, Enum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"


class PermissionMode(str, Enum):
    READ_ONLY = "read-only"
    SAFE_EDIT = "safe-edit"
    DEV = "dev"
    DANGEROUS = "dangerous"
    CUSTOM = "custom"


class LLMConfig(BaseSettings):
    """单个 LLM 后端配置 — 环境变量前缀 MCC_LLM_."""

    model_config = SettingsConfigDict(
        env_prefix="MCC_LLM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    provider: LLMProvider = LLMProvider.ANTHROPIC
    model: str = Field(default="deepseek-v4-pro", description="模型名")
    api_key: str = Field(
        default="",
        description="API key。设置方式: MCC_LLM_API_KEY 环境变量 或 .env 文件",
    )
    base_url: str | None = Field(
        default=None,
        description="自定义 API 地址。留空使用官方默认地址",
    )
    max_tokens: int = Field(default=8192, ge=1, le=128_000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class Config(BaseSettings):
    """全局配置 — 环境变量前缀 MCC_.

    示例 .env 文件:

        MCC_LLM_PROVIDER=anthropic
        MCC_LLM_MODEL=deepseek-v4-pro
        MCC_LLM_API_KEY=sk-xxxxxxxx
        MCC_LLM_BASE_URL=https://api.deepseek.com/anthropic
        MCC_PERMISSION_MODE=dev
        MCC_MAX_STEPS=50
    """

    model_config = SettingsConfigDict(
        env_prefix="MCC_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── LLM ──
    llm: LLMConfig = Field(default_factory=LLMConfig)

    # ── Agent ──
    project_dir: str = Field(default=".", description="项目根目录 (支持 -C 参数覆盖)")
    max_steps: int = Field(default=50, ge=1, description="最大 agent 步数")
    cost_limit_usd: float = Field(default=5.0, ge=0.0, description="单次会话 cost 上限 (USD)")
    context_budget_tokens: int = Field(default=128_000, description="上下文 token 预算")

    # ── 权限 ──
    permission_mode: PermissionMode = Field(default=PermissionMode.DEV)

    # ── 工具 ──
    tool_delay_rounds: int = Field(default=5, ge=0, description="前 N 轮仅激活 read 工具组")

    # ── 搜索 ──
    search_backend: str = Field(
        default="auto",
        description="搜索后端: auto | duckduckgo | bing | serpapi",
    )
    search_api_key: str = Field(
        default="",
        description="搜索 API key (Bing / SerpAPI 需要，DuckDuckGo 不需要)",
    )
    search_region: str = Field(
        default="zh-CN",
        description="搜索区域 (Bing 使用: zh-CN / en-US)",
    )

    # ── 记忆 ──
    memory_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("MCC_MEMORY_DIR", "memory")),
    )

    # ── 数据库 ──
    db_path: Optional[Path] = Field(
        default=None,
        description="SQLite 数据库路径 (优先级: CLI > MCC_DB_PATH env > .mcc/db/memory.db)",
    )
    allow_paths: list[Path] = Field(
        default_factory=list,
        description="外部可访问目录白名单 (—allow-path)",
    )
    mcp_config_path: Optional[Path] = Field(
        default=None,
        description="MCP 服务器配置文件路径 (—mcp-config)",
    )
    task_id: Optional[str] = Field(
        default=None,
        description="任务 ID (—task-id, 用于后续恢复)",
    )
    resume: bool = Field(
        default=False,
        description="从断点恢复任务 (—resume)",
    )

    # ── 日志 ──
    log_level: str = "INFO"
    audit_enabled: bool = True

    @property
    def anthropic_api_key(self) -> str | None:
        """获取 Anthropic API key.

        优先级: MCC_LLM_API_KEY → ANTHROPIC_API_KEY → 空
        """
        return self.llm.api_key or os.getenv("ANTHROPIC_API_KEY") or None

    @property
    def openai_api_key(self) -> str | None:
        """获取 OpenAI API key.

        优先级: MCC_LLM_API_KEY → OPENAI_API_KEY → 空
        """
        return self.llm.api_key or os.getenv("OPENAI_API_KEY") or None

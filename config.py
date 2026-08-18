"""集中配置:读取 .env / 环境变量,选择 LLM 后端。

设计目标:开发期走公司 proxy(Anthropic 协议),测试后换个人 OpenAI,
**切换只改 .env 的 LLM_PROVIDER + 对应 base_url/key/model,不动代码。**

import 本模块时会先修好飞连 TLS 证书(certs.setup),再加载 .env。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# 1) 最早期修好公司 TLS 拦截(在任何联网库真正发请求前)。
import certs

certs.setup()

# 2) 加载项目根目录下的 .env(存在才加载;真实机器环境变量作为兜底)。
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).with_name(".env"))
except Exception:
    pass


def _clean_model(name: str) -> str:
    """去掉 Claude Code 私有的上下文档位后缀,如 'claude-opus-4-8[1m]' -> 'claude-opus-4-8'。"""
    return name.split("[", 1)[0].strip() if name else name


@dataclass
class Settings:
    provider: str
    # --- Anthropic(公司 proxy)---
    anthropic_base_url: str
    anthropic_api_key: str
    anthropic_model: str
    anthropic_source_user: str
    # --- OpenAI(个人)---
    openai_base_url: str
    openai_api_key: str
    openai_model: str
    # --- 生成参数 ---
    temperature: float
    max_tokens: int

    @property
    def active_model(self) -> str:
        return self.openai_model if self.provider == "openai" else self.anthropic_model


def get_settings() -> Settings:
    provider = os.getenv("LLM_PROVIDER", "anthropic").strip().lower()
    default_anthropic_model = _clean_model(os.getenv("ANTHROPIC_MODEL", "claude-opus-4-8"))
    return Settings(
        provider=provider,
        anthropic_base_url=os.getenv(
            "ANTHROPIC_BASE_URL", "https://models-proxy.stepfun-inc.com"
        ),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        anthropic_model=os.getenv("PLANFORGE_ANTHROPIC_MODEL", default_anthropic_model),
        anthropic_source_user=os.getenv("ANTHROPIC_SOURCE_USER", "stepfun.com"),
        openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o"),
        temperature=float(os.getenv("PLANFORGE_TEMPERATURE", "1")),
        max_tokens=int(os.getenv("PLANFORGE_MAX_TOKENS", "1000")),
    )

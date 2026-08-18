"""统一 LLM 接口 + 后端工厂。

用法:
    from llm import build_client
    client = build_client()                 # 按 config.LLM_PROVIDER 选后端
    r = client.chat(system="...", messages=[{"role": "user", "content": "hi"}])
    print(r.text)
"""
from __future__ import annotations

from .base import ChatResult, LLMClient, Message

__all__ = ["ChatResult", "LLMClient", "Message", "build_client"]


def build_client(settings=None) -> LLMClient:
    from config import get_settings

    s = settings or get_settings()
    if s.provider == "openai":
        from .openai_backend import OpenAIBackend

        return OpenAIBackend(
            base_url=s.openai_base_url, api_key=s.openai_api_key, model=s.openai_model
        )
    from .anthropic_backend import AnthropicBackend

    return AnthropicBackend(
        base_url=s.anthropic_base_url,
        api_key=s.anthropic_api_key,
        model=s.anthropic_model,
        source_user=s.anthropic_source_user,
    )

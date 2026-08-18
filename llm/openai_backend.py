"""OpenAI 协议后端(个人 OpenAI,测试后切换)。

与 Anthropic 后端实现同一个 chat() 接口,切换只改 config.LLM_PROVIDER。
"""
from __future__ import annotations

from typing import Sequence

from .base import ChatResult, Message


class OpenAIBackend:
    provider = "openai"

    def __init__(self, base_url: str, api_key: str, model: str):
        from openai import OpenAI

        self._client = OpenAI(base_url=base_url, api_key=api_key)
        self._model = model

    def chat(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        cache_system: bool = True,  # OpenAI 自动缓存,无需显式处理
    ) -> ChatResult:
        use_model = model or self._model
        msgs: list[Message] = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.extend(messages)
        resp = self._client.chat.completions.create(
            model=use_model,
            messages=msgs,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = resp.choices[0].message.content or ""
        u = getattr(resp, "usage", None)
        cached = 0
        details = getattr(u, "prompt_tokens_details", None)
        if details is not None:
            cached = getattr(details, "cached_tokens", 0) or 0
        return ChatResult(
            text=text,
            input_tokens=getattr(u, "prompt_tokens", 0) or 0,
            output_tokens=getattr(u, "completion_tokens", 0) or 0,
            cache_read_tokens=cached,
            model=use_model,
            raw=resp,
        )

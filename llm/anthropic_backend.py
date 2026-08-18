"""Anthropic 协议后端(公司 StepFun proxy 现用)。

- 自定义头 x-source-user(proxy 要求)
- persona system prompt 加 cache_control 做 prompt caching(4 个 agent 人设反复调用,省 token)
- 若 proxy 不支持 cache_control,自动回退为不带缓存重试
"""
from __future__ import annotations

from typing import Sequence

from .base import ChatResult, Message


class AnthropicBackend:
    provider = "anthropic"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        source_user: str | None = None,
        extra_headers: dict | None = None,
    ):
        import anthropic

        headers: dict[str, str] = {}
        if source_user:
            headers["x-source-user"] = source_user
        if extra_headers:
            headers.update(extra_headers)
        self._client = anthropic.Anthropic(
            base_url=base_url,
            api_key=api_key,
            default_headers=headers or None,
            max_retries=4,
            timeout=150.0,
        )
        self._model = model

    def chat(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        cache_system: bool = True,
    ) -> ChatResult:
        use_model = model or self._model

        def _create(sys_param, temp, mt, think=True):
            kwargs = dict(
                model=use_model,
                system=sys_param,
                messages=list(messages),
                temperature=temp,
                max_tokens=mt,
            )
            if think:
                # Disable extended thinking. This proxy's opus otherwise expands its
                # thinking to fill max_tokens (minutes per call); disabling → seconds.
                kwargs["thinking"] = {"type": "disabled"}
            return self._client.messages.create(**kwargs)

        def _text(resp) -> str:
            return "".join(
                getattr(b, "text", "") for b in resp.content
                if getattr(b, "type", None) == "text"
            )

        if cache_system and system:
            sys_param = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        else:
            sys_param = system or ""

        try:
            resp = _create(sys_param, temperature, max_tokens)
        except Exception:
            # 回退:去 cache_control、temperature=1、并去掉 thinking 参数(兼容不支持的模型)
            resp = _create(system or "", 1, max_tokens, think=False)

        text = _text(resp)
        if not text.strip():
            # 兜底:极少数情况 text 仍为空,用更大预算重试一次
            big = max(max_tokens * 2, 6000)
            try:
                resp = _create(sys_param, temperature, big)
            except Exception:
                resp = _create(system or "", 1, big, think=False)
            text = _text(resp)
        u = getattr(resp, "usage", None)
        return ChatResult(
            text=text,
            input_tokens=getattr(u, "input_tokens", 0) or 0,
            output_tokens=getattr(u, "output_tokens", 0) or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
            model=use_model,
            raw=resp,
        )

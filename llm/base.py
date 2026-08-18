"""LLM 抽象层:一个 chat() 接口,两个后端(Anthropic / OpenAI)可切换。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence

# 对话消息:{"role": "user" | "assistant", "content": str}
Message = dict


@dataclass
class ChatResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    model: str = ""
    raw: Any = None


class LLMClient(Protocol):
    provider: str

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
        ...

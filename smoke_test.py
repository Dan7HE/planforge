"""M0 连通性冒烟测试:验证公司 proxy 能通,并探测哪些模型名可用。

用法(项目根目录):.venv/bin/python smoke_test.py
"""
from __future__ import annotations

import config
from llm import build_client

# 候选模型名:proxy 主模型、去后缀变体、已知的 step 模型
CANDIDATES = [
    "claude-opus-4-8[1m]",
    "claude-opus-4-8",
    "step-3.8-code-alpha",
]


def main() -> None:
    s = config.get_settings()
    print(f"provider      = {s.provider}")
    print(f"base_url      = {s.anthropic_base_url}")
    print(f"source_user   = {s.anthropic_source_user}")
    print(f"default_model = {s.anthropic_model}")
    print(f"api_key set   = {bool(s.anthropic_api_key)} (len={len(s.anthropic_api_key)})")
    print("-" * 60)

    client = build_client(s)
    working: list[str] = []
    for m in CANDIDATES:
        try:
            r = client.chat(
                system="You are a terse assistant.",
                messages=[{"role": "user", "content": "Reply with exactly: PONG"}],
                model=m,
                max_tokens=16,
                temperature=0,
            )
            print(
                f"[OK]   {m!r}: {r.text!r} "
                f"in={r.input_tokens} out={r.output_tokens} "
                f"cache_r={r.cache_read_tokens} cache_w={r.cache_write_tokens}"
            )
            working.append(m)
        except Exception as e:
            print(f"[FAIL] {m!r}: {type(e).__name__}: {str(e)[:200]}")

    print("-" * 60)
    print("WORKING MODELS:", working)
    if working:
        print(f"\n建议在 .env 里设 PLANFORGE_ANTHROPIC_MODEL={working[0]}")


if __name__ == "__main__":
    main()

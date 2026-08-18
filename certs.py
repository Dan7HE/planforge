"""解决公司零信任客户端(飞连 FeiLian)TLS 拦截导致的证书校验失败。

把系统钥匙串里的根证书(含公司注入的 CA)合并进 certifi 的 bundle,
并在进程启动最早期设置 SSL_CERT_FILE / REQUESTS_CA_BUNDLE,
使 httpx(anthropic/openai)、requests 都信任这些证书。

务必在发起任何联网请求之前调用 setup()。config.py 在 import 时已调用。
参考实现:~/PyCharmMiscProject/feishu-secretary/certs.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BUNDLE = Path(__file__).with_name("corp-ca-bundle.pem")

_MAC_KEYCHAINS = (
    "/Library/Keychains/System.keychain",
    "/System/Library/Keychains/SystemRootCertificates.keychain",
)


def _build_bundle() -> None:
    parts: list[bytes] = []
    try:
        import certifi

        parts.append(Path(certifi.where()).read_bytes())
    except Exception:
        pass
    if sys.platform == "darwin":
        for kc in _MAC_KEYCHAINS:
            try:
                out = subprocess.run(
                    ["security", "find-certificate", "-a", "-p", kc],
                    capture_output=True,
                    timeout=30,
                ).stdout
                if out:
                    parts.append(out)
            except Exception:
                pass
    BUNDLE.write_bytes(b"\n".join(parts))


def setup(force: bool = False) -> str:
    """确保合并后的 CA bundle 存在并导出到环境变量,返回 bundle 路径。"""
    if force or not (BUNDLE.exists() and BUNDLE.stat().st_size > 0):
        _build_bundle()
    path = str(BUNDLE)
    os.environ.setdefault("SSL_CERT_FILE", path)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", path)
    return path

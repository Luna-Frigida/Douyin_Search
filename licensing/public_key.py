# -*- coding: utf-8 -*-
"""客户端内置的公钥。由 tools/gen_keys.py 自动生成，请勿手改。

这里只有公钥，可以随 exe 公开分发；私钥保存在发码器的 keygen/keys/ 下，
不会进入客户端。
"""

from __future__ import annotations

# 当前用于签发的密钥编号：1
KEY_ID = 1

PUBLIC_KEYS: dict[int, str] = {
    1: '862a7fc514ba650c62d3c886cbcc847aa10d7aaabf2adf84c59f4bc1117fd6a6',
}


def public_hex(key_id: int) -> str | None:
    return PUBLIC_KEYS.get(int(key_id))


def fingerprint(key_id: int | None = None) -> str:
    value = PUBLIC_KEYS.get(KEY_ID if key_id is None else int(key_id))
    return crypto_fingerprint(value) if value else ""


def crypto_fingerprint(public: str) -> str:
    import hashlib

    return hashlib.sha256(bytes.fromhex(public)).hexdigest().upper()[:16]

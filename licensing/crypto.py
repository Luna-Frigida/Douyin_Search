# -*- coding: utf-8 -*-
"""Ed25519 签名：发码器用私钥签，客户端只用公钥验签。

私钥永远不进客户端。客户端 exe 被解包也只能拿到公钥，
最多能自己伪造"验证通过"的界面，无法给别人的机器造出有效激活码。
"""

from __future__ import annotations

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

SEED_SIZE = 32
SIGNATURE_SIZE = 64


class KeyFormatError(ValueError):
    """密钥格式错误。"""


def generate_seed() -> bytes:
    return Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )


def public_from_seed(seed: bytes) -> bytes:
    if len(seed) != SEED_SIZE:
        raise KeyFormatError("私钥长度必须是 32 字节")
    key = Ed25519PrivateKey.from_private_bytes(seed)
    return key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def seed_from_hex(text: str) -> bytes:
    try:
        seed = bytes.fromhex("".join((text or "").split()))
    except ValueError as exc:
        raise KeyFormatError("私钥不是合法的十六进制") from exc
    if len(seed) != SEED_SIZE:
        raise KeyFormatError("私钥长度必须是 32 字节")
    return seed


def sign(seed: bytes, message: bytes) -> bytes:
    return Ed25519PrivateKey.from_private_bytes(seed).sign(message)


def verify(public_hex: str, message: bytes, signature: bytes) -> bool:
    try:
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex))
    except (ValueError, TypeError):
        return False
    if len(signature) != SIGNATURE_SIZE:
        return False
    try:
        pub.verify(signature, message)
        return True
    except InvalidSignature:
        return False
    except Exception:  # noqa: BLE001
        return False


def fingerprint(public_hex: str) -> str:
    """公钥短指纹，方便发码器上核对"客户端内置的是不是这把钥匙"。"""
    import hashlib

    digest = hashlib.sha256(bytes.fromhex(public_hex)).hexdigest().upper()
    return digest[:16]

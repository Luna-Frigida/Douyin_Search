# -*- coding: utf-8 -*-
"""激活码的二进制格式与文本编码。

一份激活码 = 32 字节载荷 + 64 字节 Ed25519 签名 = 96 字节，
再用 Base32 编码成可粘贴的文本（约 154 个字符，每 8 位加一个分隔符）。

载荷布局（little-endian，共 32 字节）：

    offset  size  field
    0       2     magic          b"DL"
    2       1     format         格式版本，当前 1
    3       1     key_id         签名密钥编号
    4       1     product        产品编号，本产品 1
    5       1     flags          bit0 = 永久授权
    6       12    machine_tag    sha256(机器码)[:12]
    18      4     issued_at     签发时间（Unix 秒）
    22      4     expires_at    到期时间（Unix 秒，永久授权填 0）
    26      4     license_id    随机编号，用于台账去重
    30      2     features      预留功能位

激活码本身不含任何私钥信息，客户端只能验签、不能签发；
因此把 exe 交给别人也无法自己造出有效激活码。
"""

from __future__ import annotations

import base64
import hashlib
import struct
from dataclasses import dataclass

MAGIC = b"DL"
FORMAT_VERSION = 1
PRODUCT_ID = 1

FLAG_PERPETUAL = 1 << 0

PAYLOAD_SIZE = 32
SIGNATURE_SIZE = 64
TOKEN_SIZE = PAYLOAD_SIZE + SIGNATURE_SIZE

CODE_PREFIX = "DS1"
_ALPHABET = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")

_STRUCT = struct.Struct("<2sBBBB12sIIIH")

MAX_EXPIRES = 4102444800  # 2100-01-01，留有余量


class CodeError(ValueError):
    """激活码格式错误。"""


@dataclass(frozen=True)
class Payload:
    key_id: int
    product: int
    flags: int
    machine_tag: bytes
    issued_at: int
    expires_at: int
    license_id: int
    features: int
    format: int = FORMAT_VERSION

    @property
    def perpetual(self) -> bool:
        return bool(self.flags & FLAG_PERPETUAL)

    def encode(self) -> bytes:
        return _STRUCT.pack(
            MAGIC,
            self.format,
            self.key_id,
            self.product,
            self.flags,
            self.machine_tag,
            self.issued_at,
            self.expires_at,
            self.license_id,
            self.features,
        )


def machine_tag(machine_code: str) -> bytes:
    """机器码 → 载荷里的 12 字节绑定值。"""
    return hashlib.sha256(machine_code.strip().upper().encode("utf-8")).digest()[:12]


def build_payload(
    *,
    key_id: int,
    machine_code: str,
    issued_at: int,
    expires_at: int,
    license_id: int,
    perpetual: bool = False,
    features: int = 0,
) -> Payload:
    flags = FLAG_PERPETUAL if perpetual else 0
    return Payload(
        key_id=key_id,
        product=PRODUCT_ID,
        flags=flags,
        machine_tag=machine_tag(machine_code),
        issued_at=int(issued_at),
        expires_at=0 if perpetual else int(expires_at),
        license_id=int(license_id),
        features=int(features),
    )


def parse_payload(raw: bytes) -> Payload:
    if len(raw) != PAYLOAD_SIZE:
        raise CodeError("载荷长度不对")
    (
        magic,
        fmt,
        key_id,
        product,
        flags,
        tag,
        issued_at,
        expires_at,
        license_id,
        features,
    ) = _STRUCT.unpack(raw)
    if magic != MAGIC:
        raise CodeError("不是本产品的激活码")
    if fmt != FORMAT_VERSION:
        raise CodeError(f"激活码格式版本不支持：{fmt}")
    if len(tag) != 12:
        raise CodeError("机器绑定字段长度不对")
    if not perpetual_ok(flags) and expires_at > MAX_EXPIRES:
        raise CodeError("到期时间超出范围")
    return Payload(
        key_id=key_id,
        product=product,
        flags=flags,
        machine_tag=tag,
        issued_at=issued_at,
        expires_at=expires_at,
        license_id=license_id,
        features=features,
        format=fmt,
    )


def perpetual_ok(flags: int) -> bool:
    return bool(flags & FLAG_PERPETUAL)


# ------------------------------------------------------------------ 文本编码
def encode_token(raw_payload: bytes, signature: bytes) -> str:
    """32+64 字节 → 带前缀、按 8 位分组的 Base32 文本。"""
    if len(raw_payload) != PAYLOAD_SIZE:
        raise CodeError("载荷长度不对")
    if len(signature) != SIGNATURE_SIZE:
        raise CodeError("签名长度不对")
    body = base64.b32encode(raw_payload + signature).decode("ascii").rstrip("=")
    groups = "-".join(body[i : i + 8] for i in range(0, len(body), 8))
    return f"{CODE_PREFIX}-{groups}"


def decode_token(text: str) -> tuple[bytes, bytes]:
    """粘贴来的文本 → (载荷, 签名)。容忍空格、换行、大小写、缺少分隔符。"""
    if not isinstance(text, str):
        raise CodeError("激活码必须是文本")
    s = "".join(text.split()).upper()
    if not s:
        raise CodeError("激活码为空")

    # 正常情况带 "DS1-" 前缀；万一客户那边把前缀/分隔符弄没了，再试一次原文
    candidates = []
    if s.startswith(CODE_PREFIX):
        candidates.append(s[len(CODE_PREFIX) :])
    candidates.append(s)

    for candidate in candidates:
        cleaned = "".join(ch for ch in candidate if ch in _ALPHABET)
        if len(cleaned) < 16:
            continue
        pad = (-len(cleaned)) % 8
        try:
            raw = base64.b32decode(cleaned + "=" * pad)
        except Exception:  # noqa: BLE001
            continue
        if len(raw) == TOKEN_SIZE:
            return raw[:PAYLOAD_SIZE], raw[PAYLOAD_SIZE:]
    raise CodeError("激活码内容无法解析，或复制不完整（长度不对）")


def checksum(text: str) -> str:
    """给台账里存一份短摘要，用于去重和人工核对。"""
    return hashlib.sha256("".join(text.split()).upper().encode("utf-8")).hexdigest()[:16]

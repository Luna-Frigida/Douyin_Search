# -*- coding: utf-8 -*-
"""离线授权：机器码、激活码编解码、Ed25519 签名校验、本地许可状态。"""

from .machine import (
    compute_machine_code,
    current_machine_code,
    is_valid_machine_code,
    normalize_machine_code,
    pretty_machine_code,
)

__all__ = [
    "compute_machine_code",
    "current_machine_code",
    "is_valid_machine_code",
    "normalize_machine_code",
    "pretty_machine_code",
]

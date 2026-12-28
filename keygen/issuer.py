# -*- coding: utf-8 -*-
"""发码器（中控）内部逻辑：签发激活码、记账、校验。

只有这台机器上有私钥，所以只有这里能生成有效激活码。
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from licensing import codec, crypto, public_key  # noqa: E402
from licensing.machine import normalize_machine_code  # noqa: E402

PRIVATE_KEY = ROOT / "keygen" / "keys" / "ed25519_private.hex"
LEDGER = ROOT / "keygen" / "data" / "ledger.json"

PRESETS = [
    ("1 天", 1),
    ("3 天", 3),
    ("7 天", 7),
    ("15 天", 15),
    ("30 天", 30),
    ("90 天", 90),
    ("180 天", 180),
    ("365 天", 365),
]
PRESET_CUSTOM_DAYS = "自定义天数"
PRESET_CUSTOM_DATE = "指定到期日"
PRESET_PERPETUAL = "永久"


class IssueError(ValueError):
    """签发失败，消息可直接给操作者看。"""


@dataclass
class Issued:
    code: str
    machine: str
    expires_at: int
    perpetual: bool
    license_id: int
    key_id: int
    issued_at: int
    note: str

    @property
    def expires_text(self) -> str:
        if self.perpetual:
            return "永久"
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.expires_at))


def load_seed() -> bytes:
    if not PRIVATE_KEY.exists():
        raise IssueError(
            f"找不到私钥：{PRIVATE_KEY}\n"
            "请先在项目根目录执行：python tools/gen_keys.py"
        )
    try:
        return crypto.seed_from_hex(PRIVATE_KEY.read_text(encoding="utf-8"))
    except crypto.KeyFormatError as exc:
        raise IssueError(f"私钥文件损坏：{exc}") from exc


def key_info() -> dict:
    """私钥是否可用、对应哪把公钥。"""
    info = {
        "ok": False,
        "key_id": None,
        "fingerprint": "",
        "message": "",
        "path": str(PRIVATE_KEY),
    }
    try:
        seed = load_seed()
    except IssueError as exc:
        info["message"] = str(exc)
        return info
    public = crypto.public_from_seed(seed).hex()
    info["fingerprint"] = crypto.fingerprint(public)
    for key_id, value in public_key.PUBLIC_KEYS.items():
        if value == public:
            info["ok"] = True
            info["key_id"] = key_id
            info["message"] = f"密钥正常，key_id={key_id}"
            return info
    info["message"] = (
        "私钥与客户端内置公钥不匹配。用它签出的激活码客户端不认，"
        "请检查是否重新生成过密钥。"
    )
    return info


# ------------------------------------------------------------------ 记账
def _read_ledger() -> list[dict]:
    if not LEDGER.exists():
        return []
    try:
        obj = json.loads(LEDGER.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return []
    if isinstance(obj, dict):
        obj = obj.get("records", [])
    return [r for r in obj if isinstance(r, dict)]


def _write_ledger(records: list[dict]):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"records": records}, ensure_ascii=False, indent=1)
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, LEDGER)


def ledger_records() -> list[dict]:
    return _read_ledger()


def find_existing(machine: str) -> list[dict]:
    """这台机器以前发过的记录（用于提醒续费而不是重复发新码）。"""
    machine = normalize_machine_code(machine)
    out = []
    now = int(time.time())
    for rec in _read_ledger():
        if str(rec.get("machine", "")).upper() != machine:
            continue
        if rec.get("perpetual"):
            rec["_expired"] = False
        else:
            rec["_expired"] = int(rec.get("expires_at") or 0) <= now
        out.append(rec)
    out.sort(key=lambda r: int(r.get("issued_at") or 0), reverse=True)
    return out


def _new_license_id(existing: set[int]) -> int:
    for _ in range(100):
        value = secrets.randbits(32)
        if value and value not in existing:
            return value
    raise IssueError("生成许可编号失败，请重试")


# ------------------------------------------------------------------ 签发
def issue(
    machine_code: str,
    *,
    days: int | None = None,
    expires_at: int | None = None,
    perpetual: bool = False,
    note: str = "",
    now: int | None = None,
) -> Issued:
    """按机器码 + 时长签发一张激活码，并写入台账。"""
    now = int(time.time()) if now is None else int(now)
    machine = normalize_machine_code(machine_code)

    info = key_info()
    if not info["ok"]:
        raise IssueError(info["message"])

    if perpetual:
        exp = 0
    elif expires_at is not None:
        exp = int(expires_at)
        if exp <= now:
            raise IssueError("到期时间必须晚于现在")
    else:
        if not days or days <= 0:
            raise IssueError("请选择授权时长")
        exp = now + int(days) * 86400

    id_seed = {0}
    for rec in _read_ledger():
        try:
            id_seed.add(int(rec.get("license_id") or 0))
        except (TypeError, ValueError):
            continue
    license_id = _new_license_id(id_seed)

    payload = codec.build_payload(
        key_id=int(info["key_id"]),
        machine_code=machine,
        issued_at=now,
        expires_at=exp,
        license_id=license_id,
        perpetual=perpetual,
    )
    raw = payload.encode()
    seed = load_seed()
    code = codec.encode_token(raw, crypto.sign(seed, raw))

    # 自检：签完立刻按客户端的方式验一遍，避免把坏码发出去
    if not crypto.verify(public_key.public_hex(payload.key_id) or "", raw, codec.decode_token(code)[1]):
        raise IssueError("签名自检失败，请检查密钥")

    records = _read_ledger()
    records.append(
        {
            "license_id": license_id,
            "machine": machine,
            "issued_at": now,
            "expires_at": exp,
            "perpetual": bool(perpetual),
            "key_id": int(info["key_id"]),
            "note": note.strip(),
            "code": code,
            "checksum": codec.checksum(code),
        }
    )
    _write_ledger(records)

    return Issued(
        code=code,
        machine=machine,
        expires_at=exp,
        perpetual=perpetual,
        license_id=license_id,
        key_id=int(info["key_id"]),
        issued_at=now,
        note=note.strip(),
    )


def inspect(code: str, machine: str | None = None) -> dict:
    """校验一张激活码，给出可读结论（发码器自查用）。"""
    out = {
        "ok": False,
        "message": "",
        "expires_text": "",
        "license_id": None,
        "machine": "",
        "machine_ok": None,
        "perpetual": False,
    }
    try:
        raw, signature = codec.decode_token(code)
        payload = codec.parse_payload(raw)
    except codec.CodeError as exc:
        out["message"] = str(exc)
        return out

    public = public_key.public_hex(payload.key_id)
    if not public:
        out["message"] = f"未知的密钥编号 {payload.key_id}"
        return out
    if not crypto.verify(public, raw, signature):
        out["message"] = "签名校验失败：激活码被改动过或复制不完整"
        return out

    out["ok"] = True
    out["license_id"] = payload.license_id
    out["perpetual"] = payload.perpetual
    out["machine"] = ""
    if machine:
        try:
            target = normalize_machine_code(machine)
            out["machine_ok"] = payload.machine_tag == codec.machine_tag(target)
        except ValueError:
            out["machine_ok"] = False

    now = int(time.time())
    if payload.perpetual:
        out["expires_text"] = "永久"
        out["message"] = "激活码有效（永久）"
    else:
        out["expires_text"] = time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(payload.expires_at)
        )
        if payload.expires_at <= now:
            out["ok"] = False
            out["message"] = f"签名有效，但已于 {out['expires_text']} 过期"
        else:
            left = max(0, int((payload.expires_at - now + 86399) // 86400))
            out["message"] = f"激活码有效，剩余 {left} 天"

    if out["machine_ok"] is False:
        out["ok"] = False
        out["message"] += "；但机器码不匹配"
    return out

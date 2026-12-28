# -*- coding: utf-8 -*-
"""授权核心：校验激活码、读写本地许可记录、判断到期。

纯离线：客户端只做验签 + 机器码比对 + 到期判断，不联网。

关于"改系统时间"：离线环境无法根治，这里做的是提高门槛——
  * 记下见过的最晚时间 last_seen，之后按 max(当前时间, last_seen) 判断到期，
    所以"先用到到期、再把时钟调回去"没用；
  * 时钟比 last_seen 早超过 CLOCK_TOLERANCE 时直接拒绝运行。
重装/删掉 data/license.json 就会清掉 last_seen，这是离线方案绕不过去的部分。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import codec, crypto, public_key
from .machine import current_machine_code

# 允许的时钟回拨容差（秒）：跨时区、休眠唤醒、NTP 校时都在这个范围内
CLOCK_TOLERANCE = 24 * 3600

# 到期前多少天开始提醒
WARN_DAYS = 7


class LicenseError(ValueError):
    """激活失败，message 直接给用户看。"""


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    path = app_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def record_path() -> Path:
    return data_dir() / "license.json"


@dataclass
class LicenseStatus:
    state: str = "none"  # none / active / expired / invalid / clock
    reason: str = ""  # ok / none / expired / machine / signature / format / clock ...
    message: str = "本机尚未激活"
    code: str = ""
    payload: codec.Payload | None = None
    expires_at: int = 0
    perpetual: bool = False
    days_left: int | None = None
    machine: str = ""
    license_id: int | None = None
    activated_at: int = 0

    @property
    def active(self) -> bool:
        return self.state == "active"

    @property
    def expires_text(self) -> str:
        if self.perpetual:
            return "永久"
        return fmt_time(self.expires_at) if self.expires_at else "—"


def fmt_time(ts: float | int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(ts)))


def fmt_date(ts: float | int) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(int(ts)))


# ------------------------------------------------------------------ 本地记录
def _read_record() -> dict:
    path = record_path()
    for candidate in (path, path.with_name(path.name + ".bak")):
        if not candidate.exists():
            continue
        try:
            obj = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        if isinstance(obj, dict) and isinstance(obj.get("code"), str):
            return obj
    return {}


def _write_record(record: dict):
    path = record_path()
    text = json.dumps(record, ensure_ascii=False, indent=1)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        if path.exists():
            try:
                os.replace(path, path.with_name(path.name + ".bak"))
            except OSError:
                pass
        os.replace(tmp, path)
    except OSError:
        # 杀软占用临时文件时直接覆盖，别让授权状态丢
        path.write_text(text, encoding="utf-8")
        try:
            tmp.unlink()
        except OSError:
            pass


def clear_record():
    path = record_path()
    for candidate in (path, path.with_name(path.name + ".bak")):
        try:
            candidate.unlink()
        except OSError:
            pass


# ------------------------------------------------------------------ 校验
def _fail(reason: str, message: str) -> LicenseStatus:
    return LicenseStatus(state="invalid", reason=reason, message=message)


def _check_payload(payload: codec.Payload, machine: str | None) -> LicenseStatus | None:
    """与时间无关的检查：产品、密钥、签名、机器绑定。"""
    if payload.product != codec.PRODUCT_ID:
        return _fail("product", "这个激活码不是本软件用的")

    public = public_key.public_hex(payload.key_id)
    if not public:
        return _fail("key", "激活码用的签名密钥未知，可能来自旧版本或被篡改")

    machine = machine or current_machine_code()
    if payload.machine_tag != codec.machine_tag(machine):
        return _fail(
            "machine",
            "激活码与本机不匹配。激活码只能用在生成它时填的那台机器上。",
        )
    return None


def verify_payload(code: str, machine: str | None = None) -> codec.Payload:
    """解出并验签，失败抛 LicenseError（消息可直接展示）。"""
    try:
        raw_payload, signature = codec.decode_token(code)
    except codec.CodeError as exc:
        raise LicenseError(str(exc)) from exc

    try:
        payload = codec.parse_payload(raw_payload)
    except codec.CodeError as exc:
        raise LicenseError(str(exc)) from exc

    problem = _check_payload(payload, machine)
    if problem is not None:
        raise LicenseError(problem.message)

    public = public_key.public_hex(payload.key_id)
    if not public or not crypto.verify(public, raw_payload, signature):
        raise LicenseError("激活码签名校验失败，可能被改动过或复制不完整")

    return payload


def evaluate(
    code: str,
    *,
    machine: str | None = None,
    now: int | None = None,
    last_seen: int = 0,
    activated_at: int = 0,
) -> LicenseStatus:
    """对一份激活码做完整判断（不落盘）。"""
    now = int(time.time()) if now is None else int(now)
    machine = machine or current_machine_code()
    base = LicenseStatus(code=code, machine=machine, activated_at=activated_at)

    if not code:
        return LicenseStatus(state="none", reason="none", message="本机尚未激活", machine=machine)

    try:
        payload = verify_payload(code, machine)
    except LicenseError as exc:
        base.state = "invalid"
        base.reason = "rejected"
        base.message = str(exc)
        return base

    base.payload = payload
    base.expires_at = payload.expires_at
    base.perpetual = payload.perpetual
    base.license_id = payload.license_id

    # 时钟回拨：声称的时间比我们见过的最晚时间还早很多
    if last_seen and now + CLOCK_TOLERANCE < last_seen:
        base.state = "clock"
        base.reason = "clock"
        base.message = (
            "检测到系统时间被调早了。请把系统时间改回正确值后重试；"
            "如确认无误，请联系软件提供方。"
        )
        return base

    effective = max(now, int(last_seen or 0))

    if not payload.perpetual:
        if effective >= payload.expires_at:
            base.state = "expired"
            base.reason = "expired"
            base.message = f"授权已于 {fmt_time(payload.expires_at)} 到期，请续费后再使用。"
            return base
        base.days_left = max(
            0, int((payload.expires_at - effective + 86399) // 86400)
        )
    else:
        base.days_left = None

    if payload.issued_at and now + CLOCK_TOLERANCE < payload.issued_at:
        base.state = "clock"
        base.reason = "clock"
        base.message = (
            f"系统时间早于激活码签发时间（{fmt_time(payload.issued_at)}），"
            "请把系统时间改正后重试。"
        )
        return base

    base.state = "active"
    base.reason = "ok"
    if payload.perpetual:
        base.message = "授权有效（永久）"
    else:
        base.message = f"授权有效，剩余 {base.days_left} 天（{base.expires_text} 到期）"
    return base


# ------------------------------------------------------------------ 对外流程
def activate(code: str, machine: str | None = None, now: int | None = None) -> LicenseStatus:
    """激活：验签 + 绑定机器 + 写入本地记录。失败抛 LicenseError。"""
    now = int(time.time()) if now is None else int(now)
    machine = machine or current_machine_code()

    payload = verify_payload(code, machine)
    if not payload.perpetual and now >= payload.expires_at:
        raise LicenseError(
            f"这个激活码已经过期（到期时间 {fmt_time(payload.expires_at)}），请重新申请。"
        )
    if payload.issued_at and now + CLOCK_TOLERANCE < payload.issued_at:
        raise LicenseError(
            f"系统时间早于激活码签发时间（{fmt_time(payload.issued_at)}），请先校正系统时间。"
        )

    record = {
        "code": code,
        "machine": machine,
        "activated_at": now,
        "last_seen": now,
        "license_id": payload.license_id,
        "checksum": codec.checksum(code),
    }
    _write_record(record)

    status = evaluate(code, machine=machine, now=now, last_seen=now, activated_at=now)
    return status


def current_status(now: int | None = None) -> LicenseStatus:
    """读取本地许可并刷新 last_seen。启动时和运行中定时调用。"""
    now = int(time.time()) if now is None else int(now)
    record = _read_record()
    if not record:
        return LicenseStatus(state="none", reason="none", message="本机尚未激活")

    code = record.get("code") or ""
    activated_at = int(record.get("activated_at") or 0)
    last_seen = int(record.get("last_seen") or 0)

    status = evaluate(
        code, now=now, last_seen=last_seen, activated_at=activated_at
    )

    # 状态正常才推进 last_seen；过期/异常保留原值，方便续费后仍然防回拨。
    # 每 5 分钟才落盘一次，避免运行中定时检查频繁写文件。
    if status.state == "active":
        new_seen = max(last_seen, now)
        if new_seen != last_seen and (new_seen - last_seen >= 300 or not last_seen):
            record["last_seen"] = new_seen
            _write_record(record)
        status.activated_at = activated_at
    return status


def machine_code_safe() -> str:
    """取机器码，失败返回空串（用于界面兜底展示）。"""
    try:
        return current_machine_code()
    except Exception:  # noqa: BLE001
        return ""


def short_root() -> str:
    """调试信息：数据目录。"""
    return str(data_dir())


def code_digest(code: str) -> str:
    return hashlib.sha256("".join(code.split()).encode("utf-8")).hexdigest()[:16]

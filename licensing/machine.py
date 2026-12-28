# -*- coding: utf-8 -*-
"""机器码：与发码器约定保持完全一致的取值与算法。

对应 PowerShell 一条命令：

    $g=(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Cryptography').MachineGuid
    $u=(Get-CimInstance Win32_ComputerSystemProduct).UUID
    $s=("DS|V1|$g|$u").ToUpperInvariant()
    $h=[System.Security.Cryptography.SHA256]::Create().ComputeHash(
        [System.Text.Encoding]::UTF8.GetBytes($s))
    -join ($h[0..15] | ForEach-Object { $_.ToString('X2') })

所以这里必须做到：拼接顺序 "DS" | "V1" | MachineGuid | SMBIOS UUID，
整体转大写，SHA-256，取前 16 字节，输出 32 位大写十六进制。

改动任何一处（顺序、分隔符、大小写、版本号）都会让已经发出去的激活码失效，
要改就必须把 MACHINE_VERSION 一起升级。
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys

PRODUCT_TAG = "DS"
MACHINE_VERSION = "V1"

_HEX32 = re.compile(r"^[0-9A-F]{32}$")

_machine_cache: str | None = None
_uuid_cache: str | None = None


# ---------------------------------------------------------------- 取 MachineGuid
def _machine_guid() -> str:
    """读注册表 HKLM\\SOFTWARE\\Microsoft\\Cryptography 的 MachineGuid。"""
    if sys.platform != "win32":
        raise OSError("机器码只支持 Windows")
    import winreg

    # 64 位系统上必须显式指定 64 位视图，否则 32 位 Python 会读到 WOW6432Node
    access = winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)
    with winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, access
    ) as key:
        value, _type = winreg.QueryValueEx(key, "MachineGuid")
    return str(value).strip()


# ------------------------------------------------------------- 取 SMBIOS UUID
def _uuid_from_smbios() -> str:
    """用 GetSystemFirmwareTable 读 SMBIOS type 1 的 UUID，格式与 CIM 一致。

    SMBIOS 规范里 UUID 的前 3 个字段是小端，后 8 字节是大端，
    按规范还原后才能和 `(Get-CimInstance Win32_ComputerSystemProduct).UUID` 对得上。
    """
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.GetSystemFirmwareTable.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.GetSystemFirmwareTable.restype = wintypes.UINT

    provider = 0x52534D42  # 'RSMB'
    size = kernel32.GetSystemFirmwareTable(provider, 0, None, 0)
    if size <= 0:
        return ""
    buf = ctypes.create_string_buffer(size)
    got = kernel32.GetSystemFirmwareTable(provider, 0, buf, size)
    if got <= 0:
        return ""
    raw = buf.raw[:got]

    # 头部 8 字节：Used20CallingMethod(1) MajorVersion(1) MinorVersion(1)
    #             DmiRevision(1) Length(4)
    if len(raw) < 8:
        return ""
    data = raw[8:]

    offset = 0
    while offset + 4 <= len(data):
        stype = data[offset]
        length = data[offset + 1]
        if length < 4 or offset + length > len(data):
            break
        if stype == 127:  # End-of-table
            break
        if stype == 1 and length >= 0x19:  # System Information
            uuid_bytes = data[offset + 0x08 : offset + 0x18]
            if len(uuid_bytes) == 16 and any(uuid_bytes):
                b = bytes(uuid_bytes)
                return (
                    f"{b[3]:02X}{b[2]:02X}{b[1]:02X}{b[0]:02X}-"
                    f"{b[5]:02X}{b[4]:02X}-"
                    f"{b[7]:02X}{b[6]:02X}-"
                    f"{b[8]:02X}{b[9]:02X}-"
                    f"{b[10]:02X}{b[11]:02X}{b[12]:02X}{b[13]:02X}"
                    f"{b[14]:02X}{b[15]:02X}"
                )
            return ""
        # 跳到下一个结构：字符串区以连续两个 0 结束
        next_offset = offset + length
        while next_offset + 1 < len(data) and not (
            data[next_offset] == 0 and data[next_offset + 1] == 0
        ):
            next_offset += 1
        offset = next_offset + 2
    return ""


def _uuid_from_powershell() -> str:
    """兜底：直接问 CIM，和发码时用的取值方式一致。"""
    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        "(Get-CimInstance Win32_ComputerSystemProduct).UUID",
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.run(
            cmd,
            capture_output=True,
            timeout=25,
            creationflags=flags,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if out.returncode != 0:
        return ""
    for line in out.stdout.decode("utf-8", "ignore").splitlines():
        line = line.strip()
        if re.fullmatch(
            r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-"
            r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}",
            line,
        ):
            return line.upper()
    return ""


def _smbios_uuid() -> str:
    global _uuid_cache
    if _uuid_cache is None:
        value = ""
        try:
            value = _uuid_from_smbios()
        except Exception:
            value = ""
        if not value:
            try:
                value = _uuid_from_powershell()
            except Exception:
                value = ""
        _uuid_cache = value
    return _uuid_cache


# ---------------------------------------------------------------- 对外接口
def compute_machine_code(guid: str | None = None, uuid: str | None = None) -> str:
    """按约定算法算机器码；参数只给测试用。"""
    if guid is None:
        guid = _machine_guid()
    if uuid is None:
        uuid = _smbios_uuid()
    if not uuid:
        raise RuntimeError(
            "读取主板 UUID 失败。请确认 WMI 服务（Winmgmt）正常，"
            "或在 PowerShell 里执行：Get-CimInstance Win32_ComputerSystemProduct"
        )
    raw = "|".join([PRODUCT_TAG, MACHINE_VERSION, str(guid), str(uuid)]).upper()
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return digest[:32]


def current_machine_code(refresh: bool = False) -> str:
    """本机机器码（进程内缓存，refresh=True 强制重算）。"""
    global _machine_cache
    if _machine_cache is None or refresh:
        _machine_cache = compute_machine_code()
    return _machine_cache


def normalize_machine_code(text: str) -> str:
    """把用户粘贴的机器码规整成 32 位大写十六进制，格式不对抛 ValueError。"""
    cleaned = re.sub(r"[\s\-_:.]", "", (text or "")).upper()
    if not _HEX32.match(cleaned):
        raise ValueError("机器码格式不对：应为 32 位十六进制字符")
    return cleaned


def is_valid_machine_code(text: str) -> bool:
    try:
        normalize_machine_code(text)
        return True
    except ValueError:
        return False


def pretty_machine_code(code: str) -> str:
    """显示成 XXXX-XXXX 形式，方便客户核对。"""
    code = normalize_machine_code(code)
    return "-".join(code[i : i + 8] for i in range(0, 32, 8))

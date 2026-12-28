# -*- coding: utf-8 -*-
"""浏览器指纹档案（UA / 屏幕 / 硬件）。

a_bogus 会把 UA 和屏幕几何信息算进签名，所以这里的值必须和 cookie
所属浏览器保持一致。换机器时用 DY_FP_* 环境变量覆盖。
"""

import os

_DEFAULTS = {
    "ua": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36"
    ),
    "browser_version": "155.0.0.0",
    "engine_version": "155.0.0.0",
    "screen_width": "2560",
    "screen_height": "1440",
    "cpu_core_num": "20",
    "device_memory": "32",
    "accept_language": "zh-CN,zh;q=0.9,en;q=0.8,zh-TW;q=0.7,ja;q=0.6",
}

_profile = None


def _env(key, default):
    return os.getenv("DY_FP_" + key.upper()) or default


def _int_env(key, default):
    try:
        return int(_env(key, str(default)))
    except (TypeError, ValueError):
        return int(default)


def get_profile() -> dict:
    global _profile
    if _profile is None:
        p = {k: _env(k, v) for k, v in _DEFAULTS.items()}
        w, h = int(p["screen_width"]), int(p["screen_height"])
        p["browser_name"] = "Chrome"
        p["os_name"] = "Windows"
        p["os_version"] = "10"
        p["platform"] = "Win32"
        p["geo"] = (
            _int_env("inner_width", w),
            _int_env("inner_height", h - 225),
            _int_env("outer_width", w),
            _int_env("outer_height", h - 48),
            _int_env("avail_width", w),
            _int_env("avail_height", h - 48),
            w,
            h,
        )
        _profile = p
    return _profile

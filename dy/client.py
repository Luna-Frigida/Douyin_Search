# -*- coding: utf-8 -*-
"""抖音 Web 接口最小客户端：直播搜索 + 用户主页（认证信息）+ 当前账号。

只保留这三个接口，其余全部不要。
"""

import json
import time
import urllib.parse
import uuid

import requests

from .abogus import ABogusPureSigner
from .fingerprint import get_profile

HOST = "https://www.douyin.com"


class AuthError(Exception):
    """cookie 失效 / 未登录（status_code 2483 等）。"""


class RiskControl(Exception):
    """触发风控。kind: captcha=验证码, frequent=请求频繁, risk=其他。"""

    def __init__(self, msg: str, kind: str = "risk"):
        super().__init__(msg)
        self.kind = kind


def parse_cookie(raw: str) -> dict:
    jar = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k, v = k.strip(), v.strip()
            if k:
                jar[k] = v
    return jar


def _b36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    return out or "0"


def gen_verify_fp() -> str:
    """生成 s_v_web_id / verifyFp（格式与浏览器一致）。"""
    u = uuid.uuid4().hex
    return f"verify_{_b36(int(time.time() * 1000))}_{u[0:8]}_{u[8:12]}_{u[12:16]}_{u[16:20]}_{u[20:32]}"


def _common_params(p: dict) -> dict:
    return {
        "device_platform": "webapp",
        "aid": "6383",
        "channel": "channel_pc_web",
        "pc_client_type": "1",
        "version_code": "170400",
        "version_name": "17.4.0",
        "cookie_enabled": "true",
        "screen_width": p["screen_width"],
        "screen_height": p["screen_height"],
        "browser_language": "zh-CN",
        "browser_platform": "Win32",
        "browser_name": p["browser_name"],
        "browser_version": p["browser_version"],
        "browser_online": "true",
        "engine_name": "Blink",
        "engine_version": p["engine_version"],
        "os_name": "Windows",
        "os_version": "10",
        "cpu_core_num": p["cpu_core_num"],
        "device_memory": p["device_memory"],
        "platform": "PC",
        "downlink": p["downlink"],
        "effective_type": p["effective_type"],
        "round_trip_time": p["round_trip_time"],
    }


def profile_from_cookie(jar: dict, base: dict) -> dict:
    """用 cookie 里的 stream_recommend_feed_params / dy_swidth 对齐指纹。

    cookie 已经写死了屏幕尺寸、CPU 核数、内存，query 里再报另一套值
    会自相矛盾，容易触发风控。
    """
    p = dict(base)
    cfg = {}
    raw = jar.get("stream_recommend_feed_params")
    if raw:
        try:
            cfg = json.loads(urllib.parse.unquote(raw))
            if isinstance(cfg, str):  # 值是二次编码的 JSON 字符串
                cfg = json.loads(cfg)
        except ValueError:
            cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    for key in ("screen_width", "screen_height", "cpu_core_num", "device_memory"):
        if cfg.get(key) not in (None, ""):
            p[key] = str(cfg[key])
    if jar.get("dy_swidth"):
        p["screen_width"] = jar["dy_swidth"]
    if jar.get("dy_sheight"):
        p["screen_height"] = jar["dy_sheight"]
    p["downlink"] = str(cfg.get("downlink") or 10)
    p["effective_type"] = str(cfg.get("effective_type") or "4g")
    p["round_trip_time"] = str(cfg.get("round_trip_time") or 50)
    w, h = int(p["screen_width"]), int(p["screen_height"])
    p["geo"] = (w, h - 225, w, h - 48, w, h - 48, w, h)
    return p


class DouyinLive:
    """一个 cookie 对应一个实例；不要跨线程共享同一个 Session。"""

    def __init__(self, cookie: str, ua: str | None = None):
        self.jar = parse_cookie(cookie)
        self.profile = profile_from_cookie(self.jar, get_profile())
        self.ua = ua or self.profile["ua"]
        self.signer = ABogusPureSigner(fixed=False, ua=self.ua, profile=self.profile)
        self.session = requests.Session()
        self._bootstrap()
        self.cookie_header = "; ".join(f"{k}={v}" for k, v in self.jar.items())
        self.headers = {
            "User-Agent": self.ua,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": self.profile["accept_language"],
            "Cookie": self.cookie_header,
            "Referer": HOST + "/",
            "sec-ch-ua": f'"Chromium";v="155", "Not(A:Brand";v="24", "Google Chrome";v="155"',
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
        }
        if self.jar.get("UIFID"):
            self.headers["uifid"] = self.jar["UIFID"]

    # ---------- 基础 ----------
    def _bootstrap(self):
        """补齐 msToken / ttwid；缺 s_v_web_id 时生成一个。"""
        need = not (self.jar.get("msToken") and self.jar.get("ttwid"))
        if need:
            try:
                r = self.session.get(
                    HOST + "/",
                    headers={"User-Agent": self.ua},
                    timeout=15,
                    cookies=self.jar,
                )
                for c in r.cookies:
                    self.jar.setdefault(c.name, c.value)
            except requests.RequestException:
                pass
        self.jar.setdefault("s_v_web_id", gen_verify_fp())

    def _get(self, path: str, params: dict, referer: str) -> dict:
        params = dict(params)
        if self.jar.get("msToken"):
            params["msToken"] = self.jar["msToken"]
        query = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        ab = self.signer.sign_query(query, host="www.douyin.com")
        vf = urllib.parse.quote(self.jar["s_v_web_id"])
        url = (
            f"{HOST}{path}?{query}"
            f"&a_bogus={urllib.parse.quote(ab, safe='')}"
            f"&verifyFp={vf}&fp={vf}"
        )
        headers = dict(self.headers)
        headers["Referer"] = referer
        try:
            r = self.session.get(url, headers=headers, timeout=20)
        except requests.RequestException as e:
            raise RiskControl(f"网络错误: {e}", kind="risk") from e
        if r.status_code == 429:
            raise RiskControl("HTTP 429 请求过于频繁", kind="frequent")
        try:
            data = r.json()
        except ValueError:
            raise RiskControl(
                f"非 JSON 响应（HTTP {r.status_code}）：{r.text[:160]}", kind="captcha"
            )
        code = data.get("status_code")
        if code == 2483:
            raise AuthError("未登录或登录态失效（2483 请先登录）")
        if code not in (0, None):
            msg = str(data.get("status_msg") or "")
            kind = "frequent" if ("频繁" in msg or code in (8, 2154)) else "risk"
            raise RiskControl(f"status_code={code} msg={msg}", kind=kind)
        return data

    # ---------- 直播搜索 ----------
    def search_live(self, keyword: str, offset: int = 0, count: int = 15) -> dict:
        params = {
            "search_channel": "aweme_live",
            "keyword": keyword,
            "search_source": "normal_search",
            "query_correct_type": "1",
            "is_filter_search": "0",
            "from_group_id": "",
            "disable_rs": "0",
            "offset": str(offset),
            "count": str(count),
            "need_filter_settings": "1" if offset == 0 else "0",
            "list_type": "single",
            "pc_search_top_1_params": '{"enable_ai_search_top_1":1}',
            **_common_params(self.profile),
        }
        referer = f"https://www.douyin.com/search/{urllib.parse.quote(keyword)}?type=live"
        return self._get("/aweme/v1/web/live/search/", params, referer)

    # ---------- 当前登录账号 ----------
    def self_info(self) -> dict:
        """用 cookie 换当前账号的昵称 / uid / sec_uid。不需要签名。"""
        try:
            r = self.session.get(
                "https://live.douyin.com/webcast/user/me/",
                params={"aid": "6383", "device_platform": "webapp", "cookie_enabled": "true"},
                headers=self.headers,
                timeout=15,
            )
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            raise RiskControl(f"账号信息解析失败: {e}", kind="captcha") from e
        user = data.get("data") or {}
        if not user.get("sec_uid"):
            raise AuthError("cookie 无效或已退出登录")
        return {
            "nickname": user.get("nickname") or "",
            "uid": str(user.get("id_str") or user.get("id") or ""),
            "sec_uid": user.get("sec_uid") or "",
            "display_id": str(user.get("display_id") or ""),
        }

    # ---------- 用户主页（认证信息） ----------
    def user_profile(self, sec_uid: str) -> dict:
        params = {
            "publish_video_strategy_type": "2",
            "source": "channel_pc_web",
            "sec_user_id": sec_uid,
            "personal_center_strategy": "1",
            "profile_other_record_enable": "1",
            "land_to": "1",
            **_common_params(self.profile),
        }
        referer = f"https://www.douyin.com/user/{sec_uid}"
        data = self._get("/aweme/v1/web/user/profile/other/", params, referer)
        return data.get("user") or {}


# ---------- 解析 ----------
def iter_lives(payload: dict):
    """直播搜索 data[] -> lives / room 对象。"""
    for item in payload.get("data") or []:
        if isinstance(item, dict):
            yield item.get("lives") or item


def pick_anchor(lives: dict) -> dict:
    """从直播结果里取主播：uid / sec_uid / nickname。

    直播搜索的 data[i].lives 是一个直播卡片对象，主播信息在 lives.author：
    author = {uid, sec_uid, nickname, room_id, custom_verify,
              enterprise_verify_reason, ...}
    """
    if not isinstance(lives, dict):
        return {}
    author = lives.get("author") if isinstance(lives.get("author"), dict) else {}
    room = lives.get("room") if isinstance(lives.get("room"), dict) else {}
    owner = author or lives.get("owner") or room.get("owner") or {}
    return {
        "uid": owner.get("uid") or owner.get("id_str") or owner.get("id"),
        "sec_uid": owner.get("sec_uid"),
        "nickname": owner.get("nickname"),
        "room_id": owner.get("room_id") or room.get("id_str") or lives.get("id_str"),
        "raw_owner": owner,
    }


def is_blue_v(user: dict) -> bool:
    """蓝V = 企业认证文案非空；黄V / 职业认证都不算。"""
    return bool(isinstance(user, dict) and user.get("enterprise_verify_reason"))


def _cert_info(user: dict) -> dict:
    ci = user.get("account_cert_info")
    if isinstance(ci, str):
        try:
            ci = json.loads(ci) if ci.strip() else {}
        except ValueError:
            ci = {}
    return ci if isinstance(ci, dict) else {}


def cert_label(user: dict) -> str:
    if user.get("enterprise_verify_reason"):
        return f"企业认证(蓝V):{user['enterprise_verify_reason']}"
    label = _cert_info(user).get("label_text")
    if label:
        return f"职业认证(黄V):{label}"
    if user.get("custom_verify"):
        return f"个人认证(黄V):{user['custom_verify']}"
    return f"认证(type={user.get('verification_type')})"

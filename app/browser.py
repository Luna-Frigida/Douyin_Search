# -*- coding: utf-8 -*-
"""自动化浏览器：手动过滑块 / 验证码（DrissionPage 版）。

无界面管理器：不显示控制条窗口，只负责启动真实 Chrome 窗口，
用户在这个窗口里手动过验证码。双击不同 CK 时复用同一个浏览器，
清掉旧 cookie 后注入新 cookie 再重新打开抖音。

用 DrissionPage 直接驱动本机 Google Chrome（不是自动化 Chromium），
不注入 webdriver，尽量减少自动化特征，让抖音验证码能正常加载。
"""

import json
import queue
import subprocess
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from dy.client import parse_cookie

URL = "https://www.douyin.com/"

# Chrome 常见安装位置（注册表拿不到时兜底）
_CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
)


def _app_root() -> Path:
    import sys

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _log_path() -> Path:
    return _app_root() / "data" / "browser.log"


def _write_log(text: str):
    try:
        path = _log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
    except Exception:
        pass


def _default_config() -> dict:
    return {
        # 浏览器可执行文件路径；留空 = 自动探测 Google Chrome
        "browser_executable": "",
        # 打开抖音的地址
        "browser_url": URL,
        # 无头模式（一般不要开，过滑块需要可见窗口）
        "browser_headless": False,
    }


def find_chrome() -> str | None:
    """找本机 Google Chrome 可执行文件，找不到返回 None。"""
    import os

    try:
        import winreg

        for root in (
            winreg.HKEY_LOCAL_MACHINE,
            winreg.HKEY_CURRENT_USER,
        ):
            try:
                key = winreg.OpenKey(
                    root,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
                )
                value, _ = winreg.QueryValueEx(key, "")
                winreg.CloseKey(key)
                if value and Path(value).exists():
                    return value
            except OSError:
                continue
    except Exception:
        pass
    for raw in _CHROME_PATHS:
        path = Path(os.path.expandvars(raw))
        if path.exists():
            return str(path)
    return None


def load_config() -> dict:
    cfg = _default_config()
    path = _app_root() / "config.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                cfg.update({k: data[k] for k in cfg if k in data})
        except (ValueError, OSError) as e:
            _write_log(f"读取 config.json 失败：{e}")
    return cfg


class _SessionSignals(QObject):
    """跨线程通知（Signal 从浏览器线程 emit 是安全的）。"""

    error = Signal(str)
    status = Signal(str)


class _DrissionSession:
    """在独立线程里管理 DrissionPage / Chrome 生命周期。"""

    def __init__(self, config: dict):
        self.signals = _SessionSignals()
        self._config = config
        self._lock = threading.Lock()
        self._queue: queue.Queue | None = None
        self._thread: threading.Thread | None = None
        self._browser = None
        self._tab = None
        self._page = None
        self._browser_pid = None
        self.last_cookie = ""
        self.browser_name = ""

    # ---------- 对外 ----------
    def start(self, raw_cookie: str):
        """切 CK：把打开/切换请求放进队列，由浏览器线程串行执行。"""
        self.last_cookie = raw_cookie or ""
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._queue = queue.Queue()
                self._thread = threading.Thread(
                    target=self._loop, args=(self._queue,), daemon=True
                )
                self._thread.start()
            q = self._queue
        q.put(("open", self.last_cookie))
        _write_log(
            f"start: 切换 CK（cookie {len(self.last_cookie)} 字符），"
            "已提交浏览器线程"
        )

    def stop(self, wait: bool = False):
        with self._lock:
            thread = self._thread
            q = self._queue
        if q is not None:
            q.put(("stop", None))
        if wait and thread is not None and thread.is_alive():
            thread.join(timeout=10)
            if thread.is_alive() and self._browser_pid:
                # 极端情况：页面加载卡住时强杀整个 Chrome 进程树，避免残留
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(self._browser_pid), "/T", "/F"],
                        capture_output=True,
                        timeout=5,
                    )
                    _write_log(f"强制结束 Chrome 进程 {self._browser_pid}")
                except Exception as e:
                    _write_log(f"强制结束 Chrome 失败：{e}")

    def is_running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    # ---------- 浏览器线程 ----------
    def _loop(self, q: queue.Queue):
        while True:
            cmd, payload = q.get()
            if cmd == "stop":
                self._close_browser()
                break
            if cmd != "open":
                continue
            # 连续双击时合并请求：只保留最新一个 CK
            stop = False
            while True:
                try:
                    nxt = q.get_nowait()
                except queue.Empty:
                    break
                if nxt[0] == "stop":
                    stop = True
                    break
                if nxt[0] == "open":
                    payload = nxt[1]
            if stop:
                self._close_browser()
                break
            try:
                self._open(payload)
            except Exception:
                _write_log("浏览器线程异常：\n" + traceback.format_exc())
                self.signals.error.emit("自动化浏览器启动异常，详见 data/browser.log")
                self._close_browser()

    def _launch_browser(self):
        from DrissionPage import Chromium, ChromiumOptions

        headless = bool(self._config.get("browser_headless", False))
        configured = (self._config.get("browser_executable") or "").strip()
        exe = configured if configured and Path(configured).exists() else find_chrome()
        if configured and not Path(configured).exists():
            self.signals.error.emit(
                f"配置文件里的浏览器路径不存在：{configured}，改用自动探测"
            )
        if exe:
            self.browser_name = f"Chrome（DrissionPage）: {exe}"
        else:
            self.browser_name = "Chrome（DrissionPage，自动探测）"

        profiles = [
            _app_root() / "data" / "chrome_profile",
            _app_root() / "data" / f"chrome_profile_{int(time.time())}",
        ]
        last_err = None
        for profile in profiles:
            try:
                profile.mkdir(parents=True, exist_ok=True)
                opt = ChromiumOptions(read_file=False)
                if exe:
                    opt.set_browser_path(exe)
                opt.set_user_data_path(str(profile))
                opt.auto_port(True, scope=(9600, 9960))
                opt.headless(headless)
                opt.set_argument("--start-maximized")
                opt.set_argument("--no-first-run")
                opt.set_argument("--no-default-browser-check")
                opt.set_argument("--lang=zh-CN")
                opt.set_argument("--disable-blink-features=AutomationControlled")
                # 不传 webdriver/自动化参数，DrissionPage 直接用本机 Chrome
                browser = Chromium(opt)
                tab = browser.latest_tab
                self._browser = browser
                self._tab = tab
                self._page = tab
                try:
                    self._browser_pid = browser.process_id
                except Exception:
                    self._browser_pid = None
                return browser, tab
            except Exception as e:
                last_err = e
                _write_log(f"浏览器启动失败（profile={profile}）：{e}")
                self._close_browser()
        raise RuntimeError(str(last_err)) if last_err else RuntimeError("无可用浏览器")

    def _open(self, raw_cookie: str):
        _write_log("正在启动 DrissionPage Chrome...")
        if self._browser is None:
            browser, tab = self._launch_browser()
            _write_log(f"浏览器已启动：{self.browser_name}")
        else:
            browser, tab = self._browser, self._tab
        if tab is None:
            raise RuntimeError("浏览器页面初始化失败")
        self.signals.status.emit(f"浏览器已启动（{self.browser_name}），正在打开抖音…")

        # 换 CK 时清掉旧 cookie，避免两个账号串号
        try:
            tab.set.cookies.clear()
        except Exception as e:
            _write_log(f"清空 cookie 失败：{e}")
        cookies = self._build_cookies(raw_cookie)
        if cookies:
            try:
                tab.set.cookies(cookies)
                _write_log(f"cookie 注入 {len(cookies)} 条")
            except Exception as e:
                _write_log(f"cookie 注入失败：{e}")
                self.signals.error.emit(f"cookie 注入失败：{e}")
        elif raw_cookie:
            _write_log("cookie 解析为空（格式可能有误）")

        try:
            tab.set.load_mode.eager()
        except Exception:
            pass
        try:
            tab.set.window.max()
            tab.set.activate()
        except Exception:
            pass

        url = self._config.get("browser_url") or URL
        try:
            tab.get(url, timeout=30)
            _write_log(f"页面打开完成：{url}")
            self.signals.status.emit("浏览器页面已打开，请手动完成验证码")
        except Exception as e:
            _write_log(f"页面打开超时/失败：{e}")
            self.signals.status.emit("浏览器已打开，页面加载较慢，可直接在窗口中操作")
        try:
            tab.set.window.max()
            tab.set.activate()
        except Exception:
            pass
        self._page = tab

    def _close_browser(self):
        browser = self._browser
        self._browser = None
        self._tab = None
        self._page = None
        self._browser_pid = None
        if browser is not None:
            try:
                browser.quit(timeout=3)
                _write_log("浏览器已关闭")
            except Exception as e:
                _write_log(f"关闭浏览器失败：{e}")

    @staticmethod
    def _build_cookies(raw: str) -> list[dict]:
        return [
            {
                "name": name,
                "value": value,
                "domain": ".douyin.com",
                "path": "/",
            }
            for name, value in parse_cookie(raw).items()
        ]


class BrowserWindow:
    """无界面管理器。保留 load_cookie / show_and_raise 兼容接口。"""

    def __init__(self, on_error=None, on_status=None):
        self.config = load_config()
        self.session = _DrissionSession(self.config)
        if on_error is not None:
            self.session.signals.error.connect(on_error)
        if on_status is not None:
            self.session.signals.status.connect(on_status)

    def load_cookie(self, raw: str, label: str):
        # label 不再显示（没有控制条窗口），保留参数兼容调用方
        self.session.start(raw)

    def show_and_raise(self):
        pass

    def close(self):
        self.session.stop(wait=True)

    def is_running(self) -> bool:
        return self.session.is_running()

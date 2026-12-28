# -*- coding: utf-8 -*-
"""程序入口。双击 run.py 或 exe 启动。

支持 `--selftest`：无界面自检（用于打包后验证依赖是否正常）。
"""

import os
import sys
import traceback
from pathlib import Path


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _log_exception(exc_type, exc_value, exc_tb):
    """打包后没有控制台，异常写到 data/error.log。"""
    try:
        log_dir = _app_dir() / "data"
        log_dir.mkdir(parents=True, exist_ok=True)
        with open(log_dir / "error.log", "a", encoding="utf-8") as f:
            f.write("=" * 60 + "\n")
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
        with open(log_dir / "error.log", "a", encoding="utf-8") as f:
            f.write("\n")
    except Exception:
        pass


def _drission_ready() -> list[str]:
    """检查 DrissionPage 模块、配置文件与可用浏览器。"""
    checks = []
    try:
        import DrissionPage  # noqa: F401

        ver = getattr(DrissionPage, "__version__", "")
        checks.append(f"DrissionPage module ok {ver}".strip())
    except Exception as e:
        checks.append(f"DrissionPage module FAILED: {e}")
        return checks

    try:
        from app.browser import find_chrome, load_config

        cfg = load_config()
        exe = (cfg.get("browser_executable") or "").strip()
        if exe:
            checks.append(f"config browser_executable: {exe}")
        else:
            chrome = find_chrome()
            checks.append(
                f"Chrome detected: {chrome}" if chrome else "Chrome NOT FOUND"
            )
    except Exception as e:
        checks.append(f"config load FAILED: {e}")
    return checks


def _selftest() -> int:
    """不显示主窗口，验证主界面与 DrissionPage 依赖。结果写 data/selftest.log。"""
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    win = None
    result = ["main window ok"]
    try:
        from app.ui import MainWindow

        # 自检不该被授权状态影响，也不该触发定时任务
        win = MainWindow(license_guard=False)
        # 自检不要覆盖用户的状态文件
        win.store.save = lambda: None
    except Exception:
        result.append("main window FAILED:\n" + traceback.format_exc())

    result += _drission_ready()

    try:
        from app.browser import BrowserWindow

        bw = BrowserWindow()
        result.append("browser manager ok")
        bw.close()
    except Exception:
        result.append("browser manager FAILED:\n" + traceback.format_exc())

    if win is not None:
        win.close()
    data_dir = _app_dir() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "selftest.log").write_text("\n".join(result), encoding="utf-8")
    app.quit()
    return 0


def _probe_browser() -> int:
    """真正启动一次浏览器（headless）验证 driver/浏览器可用，结果写 data/probe.log。"""
    import json

    result = {}
    try:
        import tempfile
        import time as _time
        from DrissionPage import Chromium, ChromiumOptions
        from app.browser import find_chrome

        opt = ChromiumOptions(read_file=False)
        chrome = find_chrome()
        if chrome:
            opt.set_browser_path(chrome)
        opt.set_user_data_path(
            str(Path(tempfile.gettempdir()) / f"douyin_probe_{int(_time.time())}")
        )
        opt.auto_port(True, scope=(9600, 9960))
        opt.headless(True)
        browser = Chromium(opt)
        try:
            tab = browser.latest_tab
            tab.get("about:blank", timeout=15)
            result["launch"] = "chrome ok"
            result["page"] = "ok"
        finally:
            try:
                browser.quit(timeout=3)
            except Exception:
                pass
    except Exception:
        result["error"] = traceback.format_exc()
    data_dir = _app_dir() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "probe.log").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return 0


def _browser_gui_test() -> int:
    """在 Qt 事件循环里异步启动自动化浏览器（同双击 CK 的路径），用于打包后验证。"""
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from app.browser import BrowserWindow

    app = QApplication(sys.argv[:1])
    messages: list[str] = []
    errors: list[str] = []
    holder = {}

    def on_status(msg: str):
        messages.append(msg)

    def on_error(msg: str):
        errors.append(msg)

    browser = BrowserWindow(on_error=on_error, on_status=on_status)
    holder["browser"] = browser
    browser.load_cookie(
        "sessionid=probe123; ttwid=probe; msToken=probe; s_v_web_id=verify_probe",
        "测试",
    )

    def finish():
        sess = browser.session
        page = sess._page
        url = ""
        if page is not None:
            try:
                url = page.url
            except Exception:
                url = ""
        result = {
            "browser_name": sess.browser_name,
            "page_ready": page is not None,
            "url": url,
            "status": messages,
            "errors": errors,
        }
        try:
            browser.close()
        except Exception:
            pass
        data_dir = _app_dir() / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "browser_gui_test.log").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        app.quit()

    QTimer.singleShot(20000, finish)
    app.exec()
    return 0


def main():
    if "--license-status" in sys.argv:
        # 排查用：控制台只打 ASCII，中文详情写 data/license_status.txt，
        # 免得客户控制台是 GBK 时看到乱码。退出码 0 = 有效，3 = 未激活/已失效
        from licensing import core

        status = core.current_status()
        machine = core.machine_code_safe() or "(read failed)"
        if status.perpetual:
            expires_ascii = "perpetual"
        elif status.expires_at:
            expires_ascii = core.fmt_time(status.expires_at)
        else:
            expires_ascii = "-"
        print(f"machine_code={machine}")
        print(f"state={status.state} reason={status.reason}")
        print(f"expires_at={expires_ascii}")
        print(f"days_left={status.days_left if status.days_left is not None else '-'}")
        detail = _app_dir() / "data" / "license_status.txt"
        try:
            detail.parent.mkdir(parents=True, exist_ok=True)
            detail.write_text(
                "\n".join(
                    [
                        f"机器码：{machine}",
                        f"状态：{status.state}（{status.reason}）",
                        f"说明：{status.message}",
                        f"到期：{status.expires_text}",
                        f"剩余天数：{status.days_left if status.days_left is not None else '—'}",
                    ]
                ),
                encoding="utf-8",
            )
            print(f"detail={detail}")
        except OSError:
            pass
        sys.exit(0 if status.active else 3)

    if "--machine-code" in sys.argv:
        from licensing import core

        machine = core.machine_code_safe()
        if not machine:
            print("读取机器码失败：请确认 WMI 服务正常", file=sys.stderr)
            sys.exit(1)
        print(machine)
        sys.exit(0)

    if "--browser-gui-test" in sys.argv:
        sys.exit(_browser_gui_test())

    if "--probe" in sys.argv:
        sys.exit(_probe_browser())

    if "--selftest" in sys.argv:
        sys.exit(_selftest())

    sys.excepthook = _log_exception
    from app.main import main as run_app

    run_app()


if __name__ == "__main__":
    main()

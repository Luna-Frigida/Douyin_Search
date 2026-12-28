# -*- coding: utf-8 -*-
"""本地状态：CK 池、关键词列表、导入导出。"""

import csv
import json
import os
import sys
import threading
from pathlib import Path

if getattr(sys, "frozen", False):
    # 打包成 exe 后 __file__ 在临时解包目录里，数据和输出要放在 exe 旁边
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent.parent

DATA = ROOT / "data"
OUT = ROOT / "out"
STATE = DATA / "state.json"

STATUS_NEW = "待检测"
STATUS_OK = "正常"
STATUS_CAPTCHA = "验证码"
STATUS_FREQ = "频繁"
STATUS_DEAD = "失效"

_HEADERS = {"cookie", "ck", "关键词", "keyword", "keywords", "账号", "昵称"}


def read_rows(path: Path) -> list[str]:
    """读取 txt / csv / xlsx 的第一列，自动跳过表头。"""
    suffix = path.suffix.lower()
    values: list[str] = []
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        for row in ws.iter_rows(values_only=True):
            if row and row[0] is not None and str(row[0]).strip():
                values.append(str(row[0]).strip())
        wb.close()
    elif suffix == ".csv":
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.reader(f):
                if row and row[0].strip():
                    values.append(row[0].strip())
    else:
        values = [
            line.strip()
            for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
    if values and values[0].lower() in _HEADERS:
        values = values[1:]
    return values


class Store:
    def __init__(self):
        DATA.mkdir(exist_ok=True)
        OUT.mkdir(exist_ok=True)
        self.cookies: list[dict] = []
        self.keywords: list[dict] = []
        self.settings: dict = {
            "interval": 1.0,
            "theme": "雾灰",
            "csv_path": str(OUT / "certified.csv"),
        }
        self._lock = threading.Lock()
        self.load()

    # ---------- 持久化 ----------
    def load(self):
        backup = STATE.with_name(STATE.name + ".bak")
        if STATE.exists():
            try:
                obj = json.loads(STATE.read_text(encoding="utf-8-sig"))
            except (ValueError, OSError):
                obj = {}
                if backup.exists():
                    try:
                        obj = json.loads(backup.read_text(encoding="utf-8-sig"))
                    except (ValueError, OSError):
                        obj = {}
        elif backup.exists():
            try:
                obj = json.loads(backup.read_text(encoding="utf-8-sig"))
            except (ValueError, OSError):
                obj = {}
        else:
            obj = {}
        if not isinstance(obj, dict):
            obj = {}
        self.cookies = obj.get("cookies", [])
        self.keywords = obj.get("keywords", [])
        settings = obj.get("settings") or {}
        if isinstance(settings, dict):
            self.settings.update(settings)
        # CSV 默认路径跟随当前 exe 目录，而不是沿用上次运行目录的绝对路径。
        # 只迁移看起来是旧默认路径（...\out\certified.csv）的配置，
        # 用户自己选过其他路径的不动。
        default_csv = OUT / "certified.csv"
        csv_path = str(self.settings.get("csv_path") or "").strip()
        if not csv_path:
            self.settings["csv_path"] = str(default_csv)
        else:
            p = Path(csv_path)
            if p.name.lower() == "certified.csv" and p.parent.name.lower() == "out":
                if p.resolve() != default_csv.resolve():
                    self.settings["csv_path"] = str(default_csv)

    def save(self):
        with self._lock:
            DATA.mkdir(exist_ok=True)
            payload = {
                "cookies": [
                    {k: v for k, v in c.items() if k != "client"} for c in self.cookies
                ],
                "keywords": self.keywords,
                "settings": self.settings,
            }
            text = json.dumps(payload, ensure_ascii=False, indent=1)
            tmp = STATE.with_name(STATE.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            try:
                if STATE.exists():
                    backup = STATE.with_name(STATE.name + ".bak")
                    try:
                        os.replace(STATE, backup)
                    except OSError:
                        pass
                os.replace(tmp, STATE)
            except OSError:
                # 兜底：直接覆盖，避免因为杀软占用临时文件而丢数据
                STATE.write_text(text, encoding="utf-8")
                try:
                    tmp.unlink()
                except OSError:
                    pass

    # ---------- CK ----------
    def add_cookies(self, raws: list[str]) -> int:
        existed = {c["cookie"] for c in self.cookies}
        added = 0
        for raw in raws:
            raw = raw.strip()
            if raw.lower().startswith("cookie:"):
                raw = raw[7:].strip()
            if not raw or raw.startswith("#") or raw in existed:
                continue
            self.cookies.append(
                {
                    "cookie": raw,
                    "nickname": "",
                    "uid": "",
                    "sec_uid": "",
                    "status": STATUS_NEW,
                }
            )
            existed.add(raw)
            added += 1
        return added

    # ---------- 关键词 ----------
    def add_keywords(self, texts: list[str]) -> int:
        existed = {k["text"] for k in self.keywords}
        added = 0
        for text in texts:
            text = text.strip()
            if not text or text in existed:
                continue
            self.keywords.append({"text": text, "searched": False, "count": 0})
            existed.add(text)
            added += 1
        return added

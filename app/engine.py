# -*- coding: utf-8 -*-
"""采集引擎：按关键词顺序爬直播搜索，CK 从上到下轮换。"""

import csv
import json
import random
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from dy.client import (
    AuthError,
    DouyinLive,
    RiskControl,
    cert_label,
    is_blue_v,
    iter_lives,
    pick_anchor,
)

from .store import OUT, STATUS_CAPTCHA, STATUS_DEAD, STATUS_FREQ, STATUS_OK, Store

CERT_FIELDS = (
    "verification_type",
    "custom_verify",
    "enterprise_verify_reason",
    "account_cert_info",
)

CSV_FIELDS = ("keyword", "nickname", "sec_uid", "uid", "cert_label", "room_id")


class StopCrawl(Exception):
    pass


class CrawlWorker(QThread):
    """UI 线程只负责画界面，所有网络请求都在这个线程里。"""

    log = Signal(str)
    cookie_row = Signal(int, str, dict)
    cookie_active = Signal(int)
    keyword_row = Signal(int, str, int)
    stats = Signal(dict)
    done = Signal(bool, str)

    def __init__(
        self,
        store: Store,
        start_index: int,
        interval: float = 1.0,
        csv_path: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.store = store
        self.start_index = start_index
        self.interval = max(0.0, float(interval))
        self.csv_path = csv_path or str(OUT / "certified.csv")
        self.cursor = 0  # 当前用第几个 CK
        self._stop = False
        self.total = 0
        self.current_kw = None
        self._tested: set[int] = set()

    # ---------- 外部控制 ----------
    def stop(self):
        self._stop = True

    def _check_stop(self):
        if self._stop:
            raise StopCrawl

    def _sleep(self, seconds: float):
        end = time.time() + seconds
        while time.time() < end:
            self._check_stop()
            time.sleep(0.1)

    # ---------- 主流程 ----------
    def run(self):
        ok, msg = True, "全部完成"
        try:
            self._loop()
        except StopCrawl:
            msg = "已停止"
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
            if self.current_kw is not None:
                kw = self.store.keywords[self.current_kw]
                if not kw.get("searched"):
                    kw["failed"] = True
                    self.keyword_row.emit(self.current_kw, "未完成", kw.get("count", 0))
        finally:
            self.store.save()
            self.done.emit(ok, msg)

    def _loop(self):
        kws = self.store.keywords
        if not kws:
            raise RuntimeError("没有关键词")
        self._log(f"从第 {self.start_index + 1} 个关键词开始：{kws[self.start_index]['text']}")
        for ki in range(self.start_index, len(kws)):
            self._check_stop()
            kw = kws[ki]
            if kw.get("searched"):
                continue
            self.current_kw = ki
            kw.pop("failed", None)
            self.keyword_row.emit(ki, "搜索中", kw.get("count", 0))
            if self._crawl_keyword(ki, kw):
                kw["searched"] = True
                self._clear_resume(kw)
                self.keyword_row.emit(ki, "已搜索", kw.get("count", 0))
                self._log(f"「{kw['text']}」完成，累计认证 {kw.get('count', 0)} 个")
            else:
                kw["failed"] = True
                page = kw.get("resume_page")
                tip = f"，下次从第 {page} 页继续" if page else ""
                self.keyword_row.emit(ki, "未完成", kw.get("count", 0))
                self._log(f"「{kw['text']}」未完成（疑似限流）{tip}")
            self.store.save()

    @staticmethod
    def _clear_resume(kw: dict):
        for key in ("resume_offset", "resume_page", "seen"):
            kw.pop(key, None)

    def _crawl_keyword(self, ki: int, kw: dict) -> bool:
        """返回 False 表示被限流/中途没有拿到数据，关键词不算完成。

        中断后从上次翻到的页继续：resume_offset / resume_page 随每页结束落盘，
        seen 记着已经处理过的 sec_uid，继续爬也不会重复写结果。
        """
        offset = int(kw.get("resume_offset") or 0)
        page = int(kw.get("resume_page") or 1)
        seen = set(kw.get("seen") or [])
        kw["seen"] = list(seen)
        resume_page = page
        if offset:
            self._log(f"{kw['text']} | 从第 {page} 页继续爬取")
        empty_retry = 0
        while page <= 200:
            self._check_stop()
            data = self._search(kw["text"], offset)
            items = list(iter_lives(data))
            if not items:
                if offset > 0:
                    # 续爬位置返回空：先原地重试一次，仍为空就当作已经到底
                    if empty_retry < 1:
                        empty_retry += 1
                        self._log(f"{kw['text']} | 第 {page} 页返回空，稍后重试一次")
                        self._sleep(max(1.5, self.interval))
                        continue
                    self._log(f"{kw['text']} | 第 {page} 页无更多结果，视为结束")
                    break
                if empty_retry < 2:
                    # 第一页就空：搜索接口被限流时会返回 status_code=0 但 data 为空，
                    # 换一个 CK 重试同一页。
                    empty_retry += 1
                    self._fail_cookie(STATUS_FREQ, "搜索返回空，疑似限流")
                    continue
                self._log(f"{kw['text']} | 第 {page} 页无数据，保留进度下次重试")
                return False
            new = 0
            for lives in items:
                anchor = pick_anchor(lives)
                sec = anchor.get("sec_uid")
                if not sec or sec in seen:
                    continue
                seen.add(sec)
                kw["seen"] = list(seen)
                new += 1
                owner = anchor.get("raw_owner") or {}
                cert = {k: owner.get(k) for k in CERT_FIELDS}
                if not is_blue_v(cert):
                    continue
                self._emit_result(kw, anchor, cert)
                kw["count"] = kw.get("count", 0) + 1
                self.total += 1
                self.keyword_row.emit(ki, "搜索中", kw["count"])
                self.stats.emit(
                    {"keyword": kw["text"], "page": page, "total": self.total}
                )
            self._log(
                f"{kw['text']} | 第 {page} 页 | 本页 {new} 个 | 蓝V {kw.get('count', 0)} 个"
            )
            has_more = data.get("has_more")
            cursor = data.get("cursor")
            nxt = cursor if isinstance(cursor, int) else offset + 15
            if nxt <= offset:
                nxt = offset + 15
            if not has_more:
                break
            if new == 0 and page > resume_page:
                # 整页都是见过的，说明到底了；继续爬会死循环
                break
            offset = nxt
            page += 1
            kw["resume_offset"] = offset
            kw["resume_page"] = page
            self.store.save()
            if self.interval:
                self._sleep(self.interval * random.uniform(0.9, 1.3))
        return True

    # ---------- 结果 ----------
    def _emit_result(self, kw: dict, anchor: dict, cert: dict):
        row = {
            "keyword": kw["text"],
            "uid": anchor.get("uid"),
            "sec_uid": anchor["sec_uid"],
            "nickname": anchor.get("nickname"),
            "room_id": anchor.get("room_id"),
            "cert_label": cert_label(cert),
            **{k: cert.get(k) for k in CERT_FIELDS},
            "ts": int(time.time()),
        }
        with open(OUT / "certified.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        self._append_csv(row)

    def _append_csv(self, row: dict):
        path = Path(self.csv_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        exists = path.exists() and path.stat().st_size > 0
        with path.open("a", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            if not exists:
                writer.writeheader()
            writer.writerow({k: row.get(k) for k in CSV_FIELDS})

    # ---------- CK ----------
    def _client(self) -> DouyinLive:
        while True:
            self._check_stop()
            if self.cursor >= len(self.store.cookies):
                raise RuntimeError("所有 CK 都不可用，已停止")
            c = self.store.cookies[self.cursor]
            client = c.get("client")
            if client is not None:
                return client
            # 本次运行还没试过就一律重新请求一次，旧的“失效/验证码”状态不作数
            if c.get("status") in (STATUS_DEAD, STATUS_CAPTCHA, STATUS_FREQ) and self.cursor in self._tested:
                self.cursor += 1
                continue
            try:
                client = DouyinLive(c["cookie"])
                info = client.self_info()
            except AuthError:
                self._tested.add(self.cursor)
                self._fail_cookie(STATUS_DEAD)
                continue
            except RiskControl as e:
                self._tested.add(self.cursor)
                self._fail_cookie(
                    STATUS_CAPTCHA if e.kind == "captcha" else STATUS_FREQ
                )
                continue
            c["client"] = client
            c.update(
                nickname=info["nickname"],
                uid=info["uid"],
                sec_uid=info["sec_uid"],
            )
            self._tested.add(self.cursor)
            self._set_cookie_status(self.cursor, STATUS_OK, info)
            self.cookie_active.emit(self.cursor)
            self._log(f"切换 CK：{info['nickname']}（uid {info['uid']}）")
            return client

    def _set_cookie_status(self, index: int, status: str, info: dict | None = None):
        c = self.store.cookies[index]
        c["status"] = status
        self.cookie_row.emit(index, status, info or {})

    def _fail_cookie(self, status: str, note: str = ""):
        index = self.cursor
        if index >= len(self.store.cookies):
            raise RuntimeError("所有 CK 都不可用，已停止")
        c = self.store.cookies[index]
        c["client"] = None
        self._tested.add(index)
        self._set_cookie_status(index, status)
        extra = f"（{note}）" if note else ""
        self._log(f"CK #{index + 1} 触发{status}{extra}，切换到下一个")
        self.cursor = index + 1

    # ---------- 搜索 ----------
    def _search(self, keyword: str, offset: int) -> dict:
        while True:
            self._check_stop()
            client = self._client()
            try:
                return client.search_live(keyword, offset=offset, count=15)
            except AuthError:
                self._fail_cookie(STATUS_DEAD)
            except RiskControl as e:
                self._fail_cookie(
                    STATUS_CAPTCHA if e.kind == "captcha" else STATUS_FREQ
                )

    # ---------- 日志 ----------
    def _log(self, text: str):
        self.log.emit(time.strftime("%H:%M:%S") + "  " + text)


class ResolveWorker(QThread):
    """解析 / 重新检测 CK：换昵称、uid、sec_uid、状态。"""

    cookie_row = Signal(int, str, dict)
    done = Signal()

    def __init__(self, store: Store, indices=None, force: bool = False, parent=None):
        super().__init__(parent)
        self.store = store
        self.indices = list(indices) if indices is not None else None
        self.force = force

    def run(self):
        targets = (
            self.indices
            if self.indices is not None
            else list(range(len(self.store.cookies)))
        )
        try:
            for i in targets:
                if i >= len(self.store.cookies):
                    continue
                c = self.store.cookies[i]
                if not self.force and c.get("status") not in (None, "", "待检测"):
                    continue
                try:
                    client = DouyinLive(c["cookie"])
                    info = client.self_info()
                    self.cookie_row.emit(i, STATUS_OK, info)
                    self.store.cookies[i].update(
                        nickname=info["nickname"],
                        uid=info["uid"],
                        sec_uid=info["sec_uid"],
                        status=STATUS_OK,
                    )
                except AuthError:
                    self.store.cookies[i]["status"] = STATUS_DEAD
                    self.cookie_row.emit(i, STATUS_DEAD, {})
                except RiskControl as e:
                    status = STATUS_CAPTCHA if e.kind == "captcha" else STATUS_FREQ
                    self.store.cookies[i]["status"] = status
                    self.cookie_row.emit(i, status, {})
                time.sleep(0.4)
        finally:
            self.done.emit()

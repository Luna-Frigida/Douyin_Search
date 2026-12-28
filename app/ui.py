# -*- coding: utf-8 -*-
"""主界面。"""

import re
import time
from pathlib import Path

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QDoubleValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLineEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from licensing import core as license_core

from .engine import CrawlWorker, ResolveWorker
from .store import (
    OUT,
    STATUS_CAPTCHA,
    STATUS_DEAD,
    STATUS_FREQ,
    STATUS_NEW,
    STATUS_OK,
    Store,
    read_rows,
)

THEMES = {
    "雾灰": {"bg": "#e7ebf1", "card": "#ffffff", "border": "#dde2e9"},
    "米杏": {"bg": "#f1eadf", "card": "#fffdf8", "border": "#e7ddcb"},
    "雾蓝": {"bg": "#e2eaf6", "card": "#fbfdff", "border": "#d7e1ee"},
    "灰绿": {"bg": "#e5eee7", "card": "#fbfdfb", "border": "#d7e3d9"},
    "淡紫": {"bg": "#e9e6f2", "card": "#fdfcff", "border": "#ded9ed"},
}

STATUS_COLORS = {
    STATUS_OK: "#16a34a",
    STATUS_CAPTCHA: "#d97706",
    STATUS_FREQ: "#b45309",
    STATUS_DEAD: "#dc2626",
    STATUS_NEW: "#6b7280",
    "检测中": "#2f6bff",
}

QSS_TEMPLATE = """
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "DengXian", "Segoe UI", sans-serif; font-size: 13px; }
QWidget#root { background: {bg}; }
QFrame#card { background: {card}; border: 1px solid {border}; border-radius: 12px; }
QLabel#title { font-size: 20px; font-weight: 700; color: #111827; }
QLabel#subtitle { color: #6b7280; font-size: 12px; }
QLabel#cardTitle { font-size: 14px; font-weight: 600; color: #111827; }
QLabel#hint { color: #9ca3af; font-size: 12px; }
QPushButton {
    background: {card}; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 6px 14px; color: #374151;
}
QPushButton:hover { background: #f3f4f6; }
QPushButton:pressed { background: #e5e7eb; }
QPushButton#primary {
    background: #2f6bff; border: none; color: #ffffff; font-weight: 600;
    padding: 7px 20px;
}
QPushButton#primary:hover { background: #235ae0; }
QPushButton#danger {
    background: #fff1f2; border: 1px solid #fecdd3; color: #e11d48;
}
QPushButton#danger:hover { background: #ffe4e6; }
QPushButton:disabled { color: #b6bac2; background: #f7f8fa; border-color: #eceef2; }
QPushButton#primary:disabled { background: #c9d7ff; color: #ffffff; }
QPushButton#danger:disabled { background: #f7f8fa; border-color: #eceef2; color: #b6bac2; }
QLineEdit {
    background: {card}; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 6px 8px; color: #374151;
}
QLineEdit:focus { border-color: #2f6bff; }
QTableWidget {
    background: transparent; border: none; outline: none;
    selection-background-color: #eef3ff;
}
QTableWidget { color: #374151; }
QTableWidget::item { padding: 6px 8px; }
QTableWidget::item:selected { background: #eef3ff; color: #111827; }
QHeaderView { background: {card}; }
QHeaderView::section {
    background: #fafbfc; border: none; border-bottom: 1px solid #eceef2;
    padding: 7px 8px; color: #8a909a; font-weight: 600;
}
QPlainTextEdit {
    background: #0f172a; color: #cbd5e1; border: none; border-radius: 8px;
    padding: 8px; font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px;
}
QFrame#footer { background: {card}; border-top: 1px solid {border}; }
QLabel#footerText { color: #6b7280; font-size: 12px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #d5d9e0; min-height: 24px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: #b9bfc9; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #d5d9e0; min-width: 24px; border-radius: 4px; }
QScrollBar::handle:horizontal:hover { background: #b9bfc9; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QStatusBar::item { border: none; }
"""


class PasteDialog(QDialog):
    """粘贴多行文本（CK 或关键词）。"""

    def __init__(self, title: str, placeholder: str, split_commas: bool = False):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(680, 320)
        self._split_commas = split_commas
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText(placeholder)
        layout.addWidget(self.edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> list[str]:
        text = self.edit.toPlainText()
        if self._split_commas:
            parts = re.split(r"[\n,，\t]+", text)
        else:
            parts = text.splitlines()
        return [p.strip() for p in parts if p.strip()]


class MainWindow(QMainWindow):
    def __init__(self, license_guard: bool = True):
        super().__init__()
        self.store = Store()
        self.crawl: CrawlWorker | None = None
        self.resolver: ResolveWorker | None = None
        self.browser = None
        self.active_cookie: int | None = None
        self.active_kw: int | None = None
        self._start_index = 0
        self._license_guard = license_guard
        self._license_blocked = False
        self._license_timer: QTimer | None = None
        self.setWindowTitle("抖音直播 · 认证主播采集")
        self.resize(1180, 860)
        self.setMinimumSize(1100, 720)
        self.theme_name = self.store.settings.get("theme", "雾灰")
        if self.theme_name not in THEMES:
            self.theme_name = "雾灰"
        self._theme = THEMES[self.theme_name]
        self._build()
        self._apply_theme(self.theme_name, save=False)
        self._refresh_cookies()
        self._refresh_keywords()
        self._refresh_start_button()
        self._refresh_license_label(license_core.current_status())
        if license_guard:
            # 运行中每分钟复查一次：到期立刻停掉采集
            self._license_timer = QTimer(self)
            self._license_timer.setInterval(60_000)
            self._license_timer.timeout.connect(self._check_license)
            self._license_timer.start()
        self._log("就绪。先导入 CK 与关键词，选择起始关键词后开始。")

    # ---------------- 主题 / 间隔 ----------------
    def _apply_theme(self, name: str, save: bool = True):
        if name not in THEMES:
            return
        self.theme_name = name
        self._theme = THEMES[name]
        css = (
            QSS_TEMPLATE.replace("{bg}", self._theme["bg"])
            .replace("{card}", self._theme["card"])
            .replace("{border}", self._theme["border"])
        )
        self.setStyleSheet(css)
        for act in self.theme_menu.actions():
            act.setChecked(act.text() == name)
        self._refresh_cookies()
        self._refresh_keywords()
        if save:
            self.store.settings["theme"] = name
            self.store.save()

    def _interval_value(self) -> float:
        try:
            value = float(self.edit_interval.text())
        except (TypeError, ValueError):
            value = 1.0
        return min(60.0, max(0.0, round(value, 1)))

    def _normalize_interval(self):
        value = self._interval_value()
        self.edit_interval.setText(f"{value:.1f}")
        self.store.settings["interval"] = value

    # ---------------- 授权 ----------------
    def _refresh_license_label(self, status=None):
        status = status or license_core.current_status()
        if status.active:
            if status.perpetual:
                text, color = "授权：永久", "#15803d"
            else:
                text = f"授权：剩余 {status.days_left} 天（{status.expires_text} 到期）"
                color = (
                    "#b45309"
                    if (status.days_left or 0) <= license_core.WARN_DAYS
                    else "#15803d"
                )
        elif status.state == "none":
            text, color = "授权：未激活", "#dc2626"
        else:
            text, color = "授权：已失效", "#dc2626"
        self.lbl_license.setText(text)
        self.lbl_license.setStyleSheet(f"color: {color};")

    def _show_license(self):
        from .activation import show_license_info

        show_license_info(self)
        status = license_core.current_status()
        self._refresh_license_label(status)
        if status.active and self._license_blocked:
            self._license_blocked = False
            QMessageBox.information(self, "授权已恢复", "授权已恢复，现在可以继续使用。")

    def _check_license(self):
        status = license_core.current_status()
        self._refresh_license_label(status)
        if status.active or self._license_blocked:
            return

        self._license_blocked = True
        if self.crawl and self.crawl.isRunning():
            self.crawl.stop()
            self.btn_stop.setEnabled(False)
        QMessageBox.warning(
            self,
            "授权失效",
            f"{status.message}\n\n采集已停止。点右上角「授权」重新输入激活码。",
        )

    # ---------------- UI ----------------
    def _build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 12)
        outer.setSpacing(12)

        outer.addLayout(self._build_header())
        outer.addWidget(self._build_cookie_card(), 3)
        outer.addWidget(self._build_keyword_card(), 3)
        outer.addWidget(self._build_log_card(), 4)
        outer.addWidget(self._build_footer())

    def _build_footer(self) -> QFrame:
        footer = QFrame(objectName="footer")
        footer.setFixedHeight(34)
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(14, 0, 14, 0)
        self.lbl_state = QLabel("就绪", objectName="footerText")
        self.lbl_stats = QLabel("关键词 0 · 认证 0", objectName="footerText")
        self.lbl_license = QLabel("授权 —", objectName="footerText")
        layout.addWidget(self.lbl_state)
        layout.addStretch(1)
        layout.addWidget(self.lbl_license)
        layout.addSpacing(12)
        layout.addWidget(self.lbl_stats)
        return footer

    def _build_header(self) -> QHBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(2)
        title = QLabel("抖音直播 · 认证主播采集", objectName="title")
        sub = QLabel("按关键词搜索直播间，只保留蓝V（企业认证）的主播", objectName="subtitle")
        box.addWidget(title)
        box.addWidget(sub)
        row = QHBoxLayout()
        row.addLayout(box)
        row.addStretch(1)
        self.btn_license = QPushButton("授权")
        self.btn_license.clicked.connect(self._show_license)
        row.addWidget(self.btn_license)
        self.theme_btn = QPushButton("配色")
        self.theme_menu = QMenu(self.theme_btn)
        for name in THEMES:
            act = self.theme_menu.addAction(name)
            act.setCheckable(True)
            act.triggered.connect(lambda _c=False, n=name: self._apply_theme(n))
        self.theme_btn.setMenu(self.theme_menu)
        row.addWidget(self.theme_btn)
        return row

    def _build_cookie_card(self) -> QFrame:
        card, layout = self._card("CK 池", "请求失败自动换下一个")
        head = layout.itemAt(0).layout()
        self.ck_count = QLabel("0", objectName="hint")
        head.insertWidget(1, self.ck_count)

        btn_import = QPushButton("导入 CK")
        btn_add = QPushButton("添加 CK")
        btn_import.clicked.connect(self._import_cookies)
        btn_add.clicked.connect(self._add_cookies)
        head.addWidget(btn_import)
        head.addWidget(btn_add)

        self.ck_table = self._table(
            ["昵称", "uid", "sec_uid", "状态"], [190, 165, 560, 90]
        )
        self.ck_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.ck_table.customContextMenuRequested.connect(self._cookie_menu)
        self.ck_table.cellDoubleClicked.connect(
            lambda row, _col: self._open_browser_for_row(row)
        )
        layout.addWidget(self.ck_table)
        return card

    def _build_keyword_card(self) -> QFrame:
        card, layout = self._card("关键词", "已搜索的自动跳过")
        head = layout.itemAt(0).layout()
        self.kw_count = QLabel("0", objectName="hint")
        head.insertWidget(1, self.kw_count)

        self.start_btn = QPushButton("起始：—")
        self.start_btn.setMinimumWidth(170)
        self.start_btn.setMaximumWidth(220)
        self.start_menu = QMenu(self.start_btn)
        self.start_btn.setMenu(self.start_menu)
        self.start_menu.aboutToShow.connect(self._fill_start_menu)
        head.addWidget(self.start_btn)
        self.btn_start = QPushButton("开始爬取", objectName="primary")
        self.btn_stop = QPushButton("停止", objectName="danger")
        self.btn_stop.setEnabled(False)
        self.btn_start.clicked.connect(self._start)
        self.btn_stop.clicked.connect(self._stop)
        head.addWidget(self.btn_start)
        head.addWidget(self.btn_stop)

        btn_import = QPushButton("导入关键词")
        btn_add = QPushButton("添加关键词")
        btn_import.clicked.connect(self._import_keywords)
        btn_add.clicked.connect(self._add_keywords)
        head.addWidget(btn_import)
        head.addWidget(btn_add)
        head.addSpacing(8)
        head.addWidget(QLabel("请求间隔", objectName="hint"))
        self.edit_interval = QLineEdit(f"{float(self.store.settings.get('interval', 1.0)):.1f}")
        self.edit_interval.setFixedWidth(64)
        self.edit_interval.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        validator = QDoubleValidator(0.0, 60.0, 1, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        validator.setLocale(QLocale.c())
        self.edit_interval.setValidator(validator)
        self.edit_interval.editingFinished.connect(self._normalize_interval)
        head.addWidget(self.edit_interval)
        head.addWidget(QLabel("s", objectName="hint"))

        self.kw_table = self._table(["关键词", "状态", "结果"], [420, 132, 80])
        self.kw_table.horizontalHeader().setStretchLastSection(True)
        self.kw_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.kw_table.customContextMenuRequested.connect(self._keyword_menu)
        self.kw_table.cellClicked.connect(self._on_keyword_clicked)
        layout.addWidget(self.kw_table)
        return card

    def _build_log_card(self) -> QFrame:
        card, layout = self._card("运行日志", "")
        head = layout.itemAt(0).layout()
        head.addWidget(QLabel("CSV 路径", objectName="hint"))
        self.csv_edit = QLineEdit(
            str(self.store.settings.get("csv_path") or (OUT / "certified.csv"))
        )
        self.csv_edit.setMinimumWidth(280)
        self.csv_edit.setMaximumWidth(520)
        self.csv_edit.editingFinished.connect(self._save_csv_path)
        head.addWidget(self.csv_edit, 1)
        btn_csv = QPushButton("选择路径")
        btn_csv.clicked.connect(self._choose_csv_path)
        head.addWidget(btn_csv)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        layout.addWidget(self.log_view)
        return card

    def _csv_path(self) -> str:
        text = self.csv_edit.text().strip()
        return text or str(OUT / "certified.csv")

    def _save_csv_path(self):
        self.store.settings["csv_path"] = self._csv_path()
        self.store.save()

    def _choose_csv_path(self):
        current = self._csv_path()
        path, _ = QFileDialog.getSaveFileName(
            self, "选择 CSV 保存路径", current, "CSV 文件 (*.csv)"
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        self.csv_edit.setText(path)
        self._save_csv_path()
        self._log(f"CSV 输出路径：{path}")

    def _card(self, title: str, hint: str):
        card = QFrame(objectName="card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(QLabel(title, objectName="cardTitle"))
        if hint:
            head.addSpacing(4)
            head.addWidget(QLabel(hint, objectName="hint"))
        head.addStretch(1)
        layout.addLayout(head)
        return card, layout

    def _table(self, headers: list[str], widths: list[int]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideNone)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        table.horizontalHeader().setHighlightSections(False)
        table.horizontalHeader().setStretchLastSection(False)
        for i, w in enumerate(widths):
            table.setColumnWidth(i, w)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        table.setMinimumHeight(140)
        return table

    def _paint_row(self, table: QTableWidget, row: int, active: bool):
        brush = (
            QBrush(QColor("#dbeafe"))
            if active
            else QBrush(QColor(self._theme["card"]))
        )
        for col in range(table.columnCount()):
            item = table.item(row, col)
            if item is not None:
                item.setBackground(brush)

    # ---------------- 数据刷新 ----------------
    def _refresh_cookies(self):
        t = self.ck_table
        t.setRowCount(len(self.store.cookies))
        for i, c in enumerate(self.store.cookies):
            values = [
                c.get("nickname") or "—",
                c.get("uid") or "—",
                c.get("sec_uid") or "—",
                c.get("status") or STATUS_NEW,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                if col == 3:
                    item.setForeground(QColor(STATUS_COLORS.get(value, "#6b7280")))
                t.setItem(i, col, item)
            t.setRowHeight(i, 34)
            self._paint_row(t, i, i == self.active_cookie)
        self.ck_count.setText(str(len(self.store.cookies)))
        self._fit_cookie_columns()

    def _fit_cookie_columns(self):
        """让状态列吃掉剩余宽度，高亮行才不会只到一半。"""
        t = self.ck_table
        if t.columnCount() < 4:
            return
        used = t.columnWidth(0) + t.columnWidth(1) + t.columnWidth(2)
        rest = t.viewport().width() - used - 2
        t.setColumnWidth(3, max(90, rest))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit_cookie_columns()

    def _update_cookie_row(self, index: int, status: str, info: dict):
        if index >= len(self.store.cookies):
            return
        c = self.store.cookies[index]
        c["status"] = status
        if info:
            c.update(
                nickname=info.get("nickname") or c.get("nickname") or "",
                uid=info.get("uid") or c.get("uid") or "",
                sec_uid=info.get("sec_uid") or c.get("sec_uid") or "",
            )
        self._refresh_cookies()
        self.store.save()

    def _refresh_keywords(self):
        t = self.kw_table
        t.setRowCount(len(self.store.keywords))
        for i, k in enumerate(self.store.keywords):
            searched = bool(k.get("searched"))
            failed = bool(k.get("failed"))
            page = k.get("resume_page")
            status = "已搜索" if searched else ("未完成" if failed else "待搜索")
            if page and not searched:
                status = f"未完成·第{page}页" if failed else f"待搜索·第{page}页"
            values = [
                k["text"],
                status,
                str(k.get("count", 0)) if k.get("count") else "",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if col == 0 and page and not searched:
                    item.setToolTip(f"{value}（中断于第 {page} 页，下次从这里继续）")
                if col == 1:
                    color = "#16a34a" if searched else ("#d97706" if failed else "#9ca3af")
                    item.setForeground(QColor(color))
                t.setItem(i, col, item)
            t.setRowHeight(i, 32)
            self._paint_row(t, i, i == self.active_kw)
        self.kw_count.setText(str(len(self.store.keywords)))

    def _mark(self, k: dict) -> str:
        if k.get("searched"):
            return "（已搜索）"
        page = k.get("resume_page")
        if k.get("failed"):
            return f"（未完成·第{page}页）" if page else "（未完成）"
        if page:
            return f"（续第{page}页）"
        return ""

    def _fill_start_menu(self):
        menu = self.start_menu
        menu.clear()
        if not self.store.keywords:
            act = menu.addAction("（还没有关键词）")
            act.setEnabled(False)
            return
        for i, k in enumerate(self.store.keywords):
            act = menu.addAction(f"{i + 1}. {k['text']}{self._mark(k)}")
            act.setCheckable(True)
            act.setChecked(i == self._start_index)
            act.triggered.connect(lambda _checked=False, idx=i: self._set_start_index(idx))

    def _set_start_index(self, index: int):
        if not (0 <= index < len(self.store.keywords)):
            return
        self._start_index = index
        k = self.store.keywords[index]
        label = k["text"] if len(k["text"]) <= 12 else k["text"][:12] + "…"
        self.start_btn.setText(f"起始：{index + 1}. {label}")
        self.start_btn.setToolTip(f"{index + 1}. {k['text']}")

    def _refresh_start_button(self):
        if not self.store.keywords:
            self._start_index = 0
            self.start_btn.setText("起始：—")
            self.start_btn.setToolTip("")
            return
        if not (0 <= self._start_index < len(self.store.keywords)):
            self._start_index = next(
                (i for i, k in enumerate(self.store.keywords) if not k.get("searched")), 0
            )
        self._set_start_index(self._start_index)

    def _on_keyword_clicked(self, row: int, _col: int):
        if self.crawl and self.crawl.isRunning():
            return
        self._set_start_index(row)

    # ---------------- 导入 / 添加 ----------------
    def _import_cookies(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "导入 CK", "", "表格 / 文本 (*.txt *.csv *.xlsx)"
        )
        if not path:
            return
        try:
            raws = read_rows(Path(path))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "读取失败", str(e))
            return
        added = self.store.add_cookies(raws)
        self.store.save()
        self._refresh_cookies()
        self._log(f"导入 CK {added} 个（文件共 {len(raws)} 行）")
        if added:
            self._resolve_cookies()

    def _add_cookies(self):
        dialog = PasteDialog(
            "添加 CK", "一行一个完整 Cookie（从浏览器请求头里复制）"
        )
        if dialog.exec() == QDialog.Accepted:
            added = self.store.add_cookies(dialog.values())
            self.store.save()
            self._refresh_cookies()
            self._log(f"添加 CK {added} 个")
            if added:
                self._resolve_cookies()

    def _import_keywords(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "导入关键词", "", "表格 / 文本 (*.txt *.csv *.xlsx)"
        )
        if not path:
            return
        try:
            rows = read_rows(Path(path))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "读取失败", str(e))
            return
        added = self.store.add_keywords(rows)
        self.store.save()
        self._refresh_keywords()
        self._refresh_start_button()
        self._log(f"导入关键词 {added} 个（文件共 {len(rows)} 行）")

    def _add_keywords(self):
        dialog = PasteDialog(
            "添加关键词", "一行一个，也支持用逗号分隔", split_commas=True
        )
        if dialog.exec() == QDialog.Accepted:
            added = self.store.add_keywords(dialog.values())
            self.store.save()
            self._refresh_keywords()
            self._refresh_start_button()
            self._log(f"添加关键词 {added} 个")

    # ---------------- CK 解析 ----------------
    def _resolve_cookies(self):
        if self.resolver and self.resolver.isRunning():
            return
        self.resolver = ResolveWorker(self.store)
        self.resolver.cookie_row.connect(self._update_cookie_row)
        self.resolver.done.connect(self._on_resolved)
        self.btn_start.setEnabled(False)
        self.lbl_state.setText("正在解析 CK…")
        self.resolver.start()

    def _on_resolved(self):
        self.store.save()
        self._refresh_cookies()
        self._log("CK 信息解析完成")
        self.lbl_state.setText("就绪")
        self.btn_start.setEnabled(True)

    # ---------------- 右键菜单 ----------------
    @staticmethod
    def _selected_rows(table: QTableWidget) -> list[int]:
        return sorted({idx.row() for idx in table.selectionModel().selectedRows()})

    def _cookie_menu(self, pos):
        table = self.ck_table
        row = table.indexAt(pos).row()
        sel = self._selected_rows(table)
        if row >= 0 and row not in sel:
            table.clearSelection()
            table.selectRow(row)
            sel = [row]
        running = bool(self.crawl and self.crawl.isRunning())
        busy = bool(self.resolver and self.resolver.isRunning())
        menu = QMenu(self)
        act_del = menu.addAction(f"删除选中（{len(sel)}）" if sel else "删除选中")
        act_del.setEnabled(bool(sel) and not running)
        act_upd = menu.addAction("更新当前状态")
        act_upd.setEnabled(bool(sel) and not running and not busy)
        menu.addSeparator()
        act_auto = menu.addAction("打开自动化")
        act_auto.setEnabled(bool(sel))
        chosen = menu.exec(table.mapToGlobal(pos))
        if chosen is act_del:
            self._delete_cookies()
        elif chosen is act_upd:
            self._revalidate_cookies()
        elif chosen is act_auto and sel:
            self._open_browser_for_row(sel[0])

    def _keyword_menu(self, pos):
        table = self.kw_table
        row = table.indexAt(pos).row()
        sel = self._selected_rows(table)
        if row >= 0 and row not in sel:
            table.clearSelection()
            table.selectRow(row)
            sel = [row]
        running = bool(self.crawl and self.crawl.isRunning())
        menu = QMenu(self)
        act_del = menu.addAction(f"删除选中（{len(sel)}）" if sel else "删除选中")
        act_del.setEnabled(bool(sel) and not running)
        if menu.exec(table.mapToGlobal(pos)) is act_del:
            self._delete_keywords()

    def _delete_cookies(self):
        rows = self._selected_rows(self.ck_table)
        if not rows:
            return
        if self.crawl and self.crawl.isRunning():
            QMessageBox.information(self, "提示", "运行中不能删除 CK")
            return
        if QMessageBox.question(
            self, "删除 CK", f"确定删除选中的 {len(rows)} 个 CK？"
        ) != QMessageBox.Yes:
            return
        for i in reversed(rows):
            if 0 <= i < len(self.store.cookies):
                del self.store.cookies[i]
        self.active_cookie = None
        self.store.save()
        self._refresh_cookies()
        self._log(f"删除 CK {len(rows)} 个")

    def _delete_keywords(self):
        rows = self._selected_rows(self.kw_table)
        if not rows:
            return
        if self.crawl and self.crawl.isRunning():
            QMessageBox.information(self, "提示", "运行中不能删除关键词")
            return
        if QMessageBox.question(
            self, "删除关键词", f"确定删除选中的 {len(rows)} 个关键词？"
        ) != QMessageBox.Yes:
            return
        for i in reversed(rows):
            if 0 <= i < len(self.store.keywords):
                del self.store.keywords[i]
        self.active_kw = None
        self._start_index = 0
        self.store.save()
        self._refresh_keywords()
        self._refresh_start_button()
        self._log(f"删除关键词 {len(rows)} 个")

    def _revalidate_cookies(self):
        rows = self._selected_rows(self.ck_table)
        if not rows:
            return
        if (self.crawl and self.crawl.isRunning()) or (
            self.resolver and self.resolver.isRunning()
        ):
            return
        for i in rows:
            if 0 <= i < len(self.store.cookies):
                self.store.cookies[i]["status"] = "检测中"
        self._refresh_cookies()
        self._log(f"重新检测 CK {len(rows)} 个…")
        self.resolver = ResolveWorker(self.store, indices=rows, force=True)
        self.resolver.cookie_row.connect(self._update_cookie_row)
        self.resolver.done.connect(self._on_resolved)
        self.btn_start.setEnabled(False)
        self.lbl_state.setText("正在检测 CK…")
        self.resolver.start()

    # ---------------- 自动化窗口 ----------------
    def _open_browser_for_row(self, row: int):
        if not (0 <= row < len(self.store.cookies)):
            return
        c = self.store.cookies[row]
        try:
            from .browser import BrowserWindow
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "无法打开自动化窗口", str(e))
            return
        if self.browser is None:
            self.browser = BrowserWindow(
                on_error=self._on_browser_error,
                on_status=self._on_browser_status,
            )
        self.browser.load_cookie(c["cookie"], c.get("nickname") or f"CK #{row + 1}")
        self.browser.show_and_raise()
        self._log(f"正在为 {c.get('nickname') or f'CK #{row + 1}'} 打开自动化浏览器…")

    def _on_browser_error(self, message: str):
        self._log(f"自动化浏览器错误：{message}")
        QMessageBox.warning(self, "自动化浏览器", message)

    def _on_browser_status(self, message: str):
        self._log(f"自动化浏览器：{message}")

    def _highlight_cookie(self, index: int):
        self.active_cookie = index
        self._refresh_cookies()

    # ---------------- 采集 ----------------
    def _start(self):
        if self.crawl and self.crawl.isRunning():
            return
        status = license_core.current_status()
        if not status.active:
            self._refresh_license_label(status)
            QMessageBox.warning(
                self,
                "授权无效",
                f"{status.message}\n\n请点右上角「授权」输入有效激活码后再采集。",
            )
            return
        if not self.store.cookies:
            QMessageBox.information(self, "提示", "请先导入或添加 CK")
            return
        if not self.store.keywords:
            QMessageBox.information(self, "提示", "请先导入或添加关键词")
            return
        if self.resolver and self.resolver.isRunning():
            QMessageBox.information(self, "提示", "CK 还在解析，请稍等")
            return
        start = max(self._start_index, 0)
        interval = self._interval_value()
        self._normalize_interval()
        if all(k.get("searched") for k in self.store.keywords[start:]):
            QMessageBox.information(self, "提示", "从该位置开始的关键词都已搜索过")
            return
        self.crawl = CrawlWorker(
            self.store, start, interval=interval, csv_path=self._csv_path()
        )
        self.crawl.log.connect(self._log)
        self.crawl.cookie_row.connect(self._update_cookie_row)
        self.crawl.cookie_active.connect(self._highlight_cookie)
        self.crawl.keyword_row.connect(self._update_keyword_row)
        self.crawl.stats.connect(self._on_stats)
        self.crawl.done.connect(self._on_done)
        self.active_cookie = None
        self.active_kw = None
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lbl_state.setText(f"运行中 · 起始关键词：{self.store.keywords[start]['text']}")
        self.crawl.start()

    def _stop(self):
        if self.crawl:
            self.crawl.stop()
            self.btn_stop.setEnabled(False)
            self.lbl_state.setText("正在停止…")

    def _update_keyword_row(self, index: int, status: str, count: int):
        if index >= len(self.store.keywords):
            return
        kw = self.store.keywords[index]
        kw["count"] = count
        if status == "搜索中":
            self.active_kw = index
        elif self.active_kw == index:
            self.active_kw = None
        row = index
        self.kw_table.setItem(row, 1, QTableWidgetItem(status))
        color = {"已搜索": "#16a34a", "未完成": "#d97706"}.get(status, "#2f6bff")
        self.kw_table.item(row, 1).setForeground(QColor(color))
        self.kw_table.setItem(row, 2, QTableWidgetItem(str(count) if count else ""))
        for i in range(self.kw_table.rowCount()):
            self._paint_row(self.kw_table, i, i == self.active_kw)
        self.lbl_stats.setText(f"关键词 {index + 1}/{len(self.store.keywords)} · 认证 {count}")

    def _on_stats(self, info: dict):
        self.lbl_stats.setText(
            f"{info['keyword']} · 第 {info['page']} 页 · 累计认证 {info['total']}"
        )

    def _on_done(self, ok: bool, msg: str):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.active_cookie = None
        self.active_kw = None
        self._refresh_keywords()
        self._refresh_start_button()
        self._refresh_cookies()
        self.lbl_state.setText("就绪")
        self._log(("完成：" if ok else "错误：") + msg)
        self.store.save()

    # ---------------- 日志 ----------------
    def _log(self, text: str):
        if not re.match(r"^\d{2}:\d{2}:\d{2}", text):
            text = time.strftime("%H:%M:%S") + "  " + text
        self.log_view.appendPlainText(text)

    # ---------------- 关闭 ----------------
    def closeEvent(self, event):  # noqa: N802
        if self._license_timer is not None:
            self._license_timer.stop()
        if self.crawl and self.crawl.isRunning():
            self.crawl.stop()
            if not self.crawl.wait(3000):
                self.crawl.terminate()
                self.crawl.wait(1000)
        if self.resolver and self.resolver.isRunning():
            if not self.resolver.wait(2000):
                self.resolver.terminate()
                self.resolver.wait(1000)
        if self.browser is not None:
            self.browser.close()
        try:
            self.store.settings["interval"] = self._interval_value()
            self.store.settings["csv_path"] = self._csv_path()
        except Exception:
            pass
        self.store.save()
        super().closeEvent(event)

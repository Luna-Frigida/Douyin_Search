# -*- coding: utf-8 -*-
"""发码器主界面：输入客户机器码 → 选时长 → 生成激活码。

只给软件作者自己用。私钥就在本目录 keys/ 下，别把整个 keygen 目录发给别人。
"""

from __future__ import annotations

import datetime as dt
import time

from PySide6.QtCore import QDate, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import issuer

QSS = """
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "Segoe UI", sans-serif; font-size: 13px; }
QWidget#root { background: #eef1f6; }
QFrame#card { background: #ffffff; border: 1px solid #dfe4ec; border-radius: 12px; }
QLabel#title { font-size: 19px; font-weight: 700; color: #111827; }
QLabel#subtitle { color: #6b7280; font-size: 12px; }
QLabel#cardTitle { font-size: 14px; font-weight: 600; color: #111827; }
QLabel#hint { color: #8a909a; font-size: 12px; }
QLabel#good { color: #15803d; font-size: 12px; }
QLabel#bad { color: #dc2626; font-size: 12px; }
QLabel#preview { color: #2f6bff; font-size: 13px; font-weight: 600; }
QFrame#banner { background: #fff1f2; border: 1px solid #fecdd3; border-radius: 8px; }
QFrame#bannerOk { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; }
QPushButton {
    background: #ffffff; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 6px 14px; color: #374151;
}
QPushButton:hover { background: #f3f4f6; }
QPushButton:pressed { background: #e5e7eb; }
QPushButton#primary { background: #2f6bff; border: none; color: #ffffff; font-weight: 600; padding: 8px 22px; }
QPushButton#primary:hover { background: #235ae0; }
QPushButton:disabled { color: #b6bac2; background: #f7f8fa; border-color: #eceef2; }
QPushButton#primary:disabled { background: #c9d7ff; color: #ffffff; }
QLineEdit, QComboBox, QSpinBox, QDateEdit {
    background: #ffffff; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 6px 8px; color: #374151;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus { border-color: #2f6bff; }
QPlainTextEdit {
    background: #0f172a; color: #e2e8f0; border: none; border-radius: 8px;
    padding: 8px; font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px;
}
QTableWidget { background: transparent; border: none; outline: none; color: #374151; }
QTableWidget::item { padding: 6px 8px; }
QTableWidget::item:selected { background: #eef3ff; color: #111827; }
QHeaderView::section {
    background: #fafbfc; border: none; border-bottom: 1px solid #eceef2;
    padding: 7px 8px; color: #8a909a; font-weight: 600;
}
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #d5d9e0; min-height: 24px; border-radius: 4px; }
QScrollBar::handle:horizontal { background: #d5d9e0; min-width: 24px; border-radius: 4px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

MONO = QFont("Consolas", 10)


class IssueDialog(QDialog):
    """生成成功后的结果窗。"""

    def __init__(self, item: issuer.Issued, parent=None):
        super().__init__(parent)
        self.setWindowTitle("激活码已生成")
        self.resize(760, 460)
        self.setStyleSheet(QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        head = QLabel(f"到期：{item.expires_text}    机器码：{item.machine}")
        head.setObjectName("cardTitle")
        layout.addWidget(head)

        hint = QLabel(
            "把下面整段发给客户，让他在软件的激活窗口粘贴。"
            "这台机器之外用不了，到期后需要重新发一张。"
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(MONO)
        self.view.setPlainText(item.code)
        layout.addWidget(self.view, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        copy = QPushButton("复制激活码")
        copy.setObjectName("primary")
        copy.clicked.connect(lambda: self._copy(item.code))
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        row.addWidget(copy)
        row.addWidget(close)
        layout.addLayout(row)

        QTimer.singleShot(50, lambda: self._copy(item.code, quiet=True))

    def _copy(self, code: str, quiet: bool = False):
        QApplication.clipboard().setText(code)
        if not quiet:
            QMessageBox.information(self, "已复制", "激活码已复制到剪贴板")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("抖音直播采集 · 发码器")
        self.resize(1080, 880)
        self.setStyleSheet(QSS)
        self._build()
        self._refresh_key_state()
        self._refresh_table()

    # ---------------- 构建 ----------------
    def _build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(12)

        outer.addLayout(self._build_header())
        outer.addWidget(self._build_issue_card())
        outer.addWidget(self._build_table_card(), 1)
        outer.addWidget(self._build_inspect_card())

    def _build_header(self):
        row = QHBoxLayout()
        box = QVBoxLayout()
        box.setSpacing(2)
        box.addWidget(QLabel("抖音直播采集 · 发码器", objectName="title"))
        box.addWidget(
            QLabel("给客户的机器码签发激活码；私钥只在本机", objectName="subtitle")
        )
        row.addLayout(box)
        row.addStretch(1)

        key_box = QVBoxLayout()
        key_box.setSpacing(2)
        self.lbl_key = QLabel("正在检查密钥…", objectName="hint")
        self.lbl_fp = QLabel("指纹 —", objectName="hint")
        key_box.addWidget(self.lbl_key)
        key_box.addWidget(self.lbl_fp)
        row.addLayout(key_box)
        return row

    def _card(self, title: str, subtitle: str = ""):
        card = QFrame(objectName="card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(QLabel(title, objectName="cardTitle"))
        if subtitle:
            head.addWidget(QLabel(subtitle, objectName="hint"))
        head.addStretch(1)
        layout.addLayout(head)
        return card, layout, head

    def _build_issue_card(self):
        card, layout, head = self._card("签发激活码", "机器码由客户从激活窗口复制")
        self.btn_issue = QPushButton("生成激活码", objectName="primary")
        self.btn_issue.clicked.connect(self._on_issue)
        head.addWidget(self.btn_issue)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)

        grid.addWidget(QLabel("客户机器码", objectName="hint"), 0, 0)
        self.edit_machine = QLineEdit()
        self.edit_machine.setPlaceholderText("32 位十六进制，例如 8E72CDF93F165A5389D7B595E3A7B7BD")
        self.edit_machine.setFont(MONO)
        self.edit_machine.textChanged.connect(self._on_machine_changed)
        grid.addWidget(self.edit_machine, 0, 1, 1, 3)

        btn_paste = QPushButton("粘贴")
        btn_paste.clicked.connect(self._paste_machine)
        grid.addWidget(btn_paste, 0, 4)

        grid.addWidget(QLabel("授权时长", objectName="hint"), 1, 0)
        self.combo_preset = QComboBox()
        for label, _days in issuer.PRESETS:
            self.combo_preset.addItem(label)
        for label in (
            issuer.PRESET_CUSTOM_DAYS,
            issuer.PRESET_CUSTOM_DATE,
            issuer.PRESET_PERPETUAL,
        ):
            self.combo_preset.addItem(label)
        self.combo_preset.setCurrentText("30 天")
        self.combo_preset.currentTextChanged.connect(self._on_preset_changed)
        grid.addWidget(self.combo_preset, 1, 1)

        self.spin_days = QSpinBox()
        self.spin_days.setRange(1, 3650)
        self.spin_days.setValue(30)
        self.spin_days.setSuffix(" 天")
        self.spin_days.valueChanged.connect(self._update_preview)
        grid.addWidget(self.spin_days, 1, 2)

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate().addDays(30))
        self.date_edit.dateChanged.connect(self._update_preview)
        grid.addWidget(self.date_edit, 1, 3)

        grid.addWidget(QLabel("备注", objectName="hint"), 2, 0)
        self.edit_note = QLineEdit()
        self.edit_note.setPlaceholderText("订单号 / 客户昵称，可留空")
        grid.addWidget(self.edit_note, 2, 1, 1, 4)

        grid.addWidget(QLabel("到期预览", objectName="hint"), 3, 0)
        self.lbl_preview = QLabel("—", objectName="preview")
        grid.addWidget(self.lbl_preview, 3, 1, 1, 4)

        layout.addLayout(grid)

        self.lbl_machine_hint = QLabel("", objectName="hint")
        layout.addWidget(self.lbl_machine_hint)

        self.edit_code = QPlainTextEdit()
        self.edit_code.setReadOnly(True)
        self.edit_code.setFont(MONO)
        self.edit_code.setPlaceholderText("生成的激活码会显示在这里")
        self.edit_code.setFixedHeight(96)
        layout.addWidget(self.edit_code)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_copy = QPushButton("复制激活码")
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._copy_code)
        self.btn_new = QPushButton("清空重填")
        self.btn_new.clicked.connect(self._reset_form)
        row.addWidget(self.btn_copy)
        row.addWidget(self.btn_new)
        layout.addLayout(row)

        self._on_preset_changed(self.combo_preset.currentText())
        return card

    def _build_table_card(self):
        card, layout, head = self._card("发放记录", "存在 keygen/data/ledger.json")
        head.addWidget(QLabel("双击一行可重新复制激活码", objectName="hint"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["生成时间", "机器码", "到期", "剩余", "备注"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._copy_selected)
        layout.addWidget(self.table, 1)
        return card

    def _build_inspect_card(self):
        card, layout, head = self._card("校验激活码", "核对客户手里那张码是否有效")
        btn = QPushButton("校验")
        btn.clicked.connect(self._on_inspect)
        head.addWidget(btn)
        row = QHBoxLayout()
        self.edit_inspect = QLineEdit()
        self.edit_inspect.setPlaceholderText("粘贴一张激活码")
        self.edit_inspect.setFont(MONO)
        row.addWidget(self.edit_inspect, 1)
        layout.addLayout(row)
        self.lbl_inspect = QLabel("", objectName="hint")
        self.lbl_inspect.setWordWrap(True)
        layout.addWidget(self.lbl_inspect)
        return card

    # ---------------- 状态 ----------------
    def _refresh_key_state(self):
        info = issuer.key_info()
        if info["ok"]:
            self.lbl_key.setText(f"密钥正常（key_id={info['key_id']}）")
            self.lbl_key.setObjectName("good")
            self.lbl_fp.setText(f"公钥指纹 {info['fingerprint']}")
            self.btn_issue.setEnabled(True)
        else:
            self.lbl_key.setText("密钥不可用：" + info["message"].replace("\n", " "))
            self.lbl_key.setObjectName("bad")
            self.lbl_fp.setText("指纹 —")
            self.btn_issue.setEnabled(False)
        self.lbl_key.style().unpolish(self.lbl_key)
        self.lbl_key.style().polish(self.lbl_key)

    def _preset_kind(self) -> str:
        text = self.combo_preset.currentText()
        for label, _days in issuer.PRESETS:
            if label == text:
                return "preset"
        if text == issuer.PRESET_CUSTOM_DAYS:
            return "days"
        if text == issuer.PRESET_CUSTOM_DATE:
            return "date"
        return "perpetual"

    def _on_preset_changed(self, _text: str):
        kind = self._preset_kind()
        self.spin_days.setEnabled(kind in ("days",))
        self.date_edit.setEnabled(kind == "date")
        self._update_preview()

    def _on_machine_changed(self, text: str):
        text = text.strip()
        if not text:
            self.lbl_machine_hint.setText("")
            return
        try:
            from licensing.machine import normalize_machine_code

            code = normalize_machine_code(text)
        except ValueError as exc:
            self.lbl_machine_hint.setText(str(exc))
            self.lbl_machine_hint.setObjectName("bad")
        else:
            self.lbl_machine_hint.setText(f"机器码有效：{code}")
            self.lbl_machine_hint.setObjectName("good")
        self.lbl_machine_hint.style().unpolish(self.lbl_machine_hint)
        self.lbl_machine_hint.style().polish(self.lbl_machine_hint)

    def _expiry_value(self) -> tuple[int | None, bool]:
        """返回 (到期时间戳, 是否永久)。"""
        kind = self._preset_kind()
        now = int(time.time())
        if kind == "perpetual":
            return None, True
        if kind == "date":
            d = self.date_edit.date().toPython()
            end = dt.datetime.combine(d, dt.time(23, 59, 59))
            return int(end.timestamp()), False
        if kind == "days":
            days = self.spin_days.value()
        else:
            days = next(
                d for label, d in issuer.PRESETS if label == self.combo_preset.currentText()
            )
        return now + days * 86400, False

    def _update_preview(self):
        expires, perpetual = self._expiry_value()
        if perpetual:
            self.lbl_preview.setText("永久授权（不会到期）")
            return
        if expires is None:
            self.lbl_preview.setText("—")
            return
        now = int(time.time())
        if expires <= now:
            self.lbl_preview.setText("到期时间早于现在，无法签发")
            return
        text = time.strftime("%Y-%m-%d %H:%M", time.localtime(expires))
        days = max(1, int((expires - now + 86399) // 86400))
        self.lbl_preview.setText(f"{text}（约 {days} 天）")

    # ---------------- 操作 ----------------
    def _paste_machine(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.edit_machine.setText(text)

    def _reset_form(self):
        self.edit_machine.clear()
        self.edit_note.clear()
        self.edit_code.clear()
        self.btn_copy.setEnabled(False)
        self.lbl_inspect.setText("")

    def _copy_code(self):
        code = self.edit_code.toPlainText().strip()
        if not code:
            return
        QApplication.clipboard().setText(code)
        QMessageBox.information(self, "已复制", "激活码已复制到剪贴板")

    def _on_issue(self):
        machine = self.edit_machine.text().strip()
        try:
            from licensing.machine import normalize_machine_code

            machine = normalize_machine_code(machine)
        except ValueError as exc:
            QMessageBox.warning(self, "机器码有误", str(exc))
            return

        existing = [r for r in issuer.find_existing(machine) if not r.get("_expired")]
        if existing:
            rec = existing[0]
            if rec.get("perpetual"):
                span = "永久"
            else:
                span = time.strftime(
                    "%Y-%m-%d %H:%M", time.localtime(int(rec.get("expires_at") or 0))
                )
            answer = QMessageBox.question(
                self,
                "这台机器已经有授权",
                f"该机器码已有未过期授权（到期 {span}）。\n"
                "如果客户是续费，继续签发即可；如果不是，请确认没有填错机器码。\n\n继续签发？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return

        expires, perpetual = self._expiry_value()
        try:
            if perpetual:
                item = issuer.issue(
                    machine, perpetual=True, note=self.edit_note.text()
                )
            elif self._preset_kind() == "date":
                item = issuer.issue(
                    machine,
                    expires_at=expires,
                    note=self.edit_note.text(),
                )
            else:
                days = (
                    self.spin_days.value()
                    if self._preset_kind() == "days"
                    else next(
                        d
                        for label, d in issuer.PRESETS
                        if label == self.combo_preset.currentText()
                    )
                )
                item = issuer.issue(machine, days=days, note=self.edit_note.text())
        except issuer.IssueError as exc:
            QMessageBox.critical(self, "签发失败", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "签发失败", f"未预期的错误：{exc}")
            return

        self.edit_code.setPlainText(item.code)
        self.btn_copy.setEnabled(True)
        self._refresh_table()
        IssueDialog(item, self).exec()

    def _selected_record(self) -> dict | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        index = rows[0].row()
        records = issuer.ledger_records()
        records.sort(key=lambda r: int(r.get("issued_at") or 0), reverse=True)
        if 0 <= index < len(records):
            return records[index]
        return None

    def _copy_selected(self, *_args):
        rec = self._selected_record()
        if not rec:
            return
        code = str(rec.get("code") or "")
        if not code:
            return
        QApplication.clipboard().setText(code)
        QMessageBox.information(self, "已复制", "该记录的激活码已复制到剪贴板")

    def _refresh_table(self):
        records = issuer.ledger_records()
        records.sort(key=lambda r: int(r.get("issued_at") or 0), reverse=True)
        self.table.setRowCount(len(records))
        now = int(time.time())
        for row, rec in enumerate(records):
            issued = int(rec.get("issued_at") or 0)
            self.table.setItem(
                row, 0, QTableWidgetItem(time.strftime("%Y-%m-%d %H:%M", time.localtime(issued)))
            )
            self.table.setItem(row, 1, QTableWidgetItem(str(rec.get("machine") or "")))

            perpetual = bool(rec.get("perpetual"))
            expires = int(rec.get("expires_at") or 0)
            if perpetual:
                expires_text, left_text, expired = "永久", "—", False
            else:
                expires_text = time.strftime("%Y-%m-%d %H:%M", time.localtime(expires))
                left = max(0, int((expires - now + 86399) // 86400))
                left_text = f"{left} 天" if expires > now else "已过期"
                expired = expires <= now

            item_exp = QTableWidgetItem(expires_text)
            item_left = QTableWidgetItem(left_text)
            if expired:
                for it in (item_exp, item_left):
                    it.setForeground(QColor("#dc2626"))
            self.table.setItem(row, 2, item_exp)
            self.table.setItem(row, 3, item_left)
            self.table.setItem(row, 4, QTableWidgetItem(str(rec.get("note") or "")))
        self.table.resizeRowsToContents()

    def _on_inspect(self):
        code = self.edit_inspect.text().strip()
        if not code:
            self.lbl_inspect.setText("先粘贴一张激活码")
            return
        info = issuer.inspect(code, self.edit_machine.text().strip() or None)
        color = "#15803d" if info["ok"] else "#dc2626"
        self.lbl_inspect.setStyleSheet(f"color: {color};")
        detail = info["message"]
        if info["expires_text"]:
            detail += f"　到期：{info['expires_text']}"
        self.lbl_inspect.setText(detail)

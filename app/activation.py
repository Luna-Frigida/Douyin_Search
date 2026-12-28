# -*- coding: utf-8 -*-
"""激活窗口：显示本机机器码、粘贴激活码、显示授权状态。

启动时如果没有有效授权，主界面根本不会创建；运行中到期也会被拦下。
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from licensing import core
from licensing.machine import pretty_machine_code

QSS = """
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "Segoe UI", sans-serif; font-size: 13px; }
QWidget#root { background: #eef1f6; }
QFrame#card { background: #ffffff; border: 1px solid #dfe4ec; border-radius: 12px; }
QLabel#title { font-size: 18px; font-weight: 700; color: #111827; }
QLabel#hint { color: #6b7280; font-size: 12px; }
QLabel#good { color: #15803d; font-size: 13px; font-weight: 600; }
QLabel#bad { color: #dc2626; font-size: 13px; font-weight: 600; }
QLineEdit {
    background: #f9fafb; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 7px 9px; color: #111827; font-family: "Consolas", monospace; font-size: 13px;
}
QPlainTextEdit {
    background: #ffffff; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 8px; color: #111827; font-family: "Consolas", monospace; font-size: 12px;
}
QPushButton {
    background: #ffffff; border: 1px solid #d7dae0; border-radius: 8px;
    padding: 7px 16px; color: #374151;
}
QPushButton:hover { background: #f3f4f6; }
QPushButton#primary { background: #2f6bff; border: none; color: #ffffff; font-weight: 600; padding: 8px 22px; }
QPushButton#primary:hover { background: #235ae0; }
QPushButton#primary:disabled { background: #c9d7ff; color: #ffffff; }
"""


class ActivationDialog(QDialog):
    """manage=True 时用于查看/续期，否则是启动前的激活门禁。"""

    def __init__(self, parent=None, manage: bool = False):
        super().__init__(parent)
        self.manage = manage
        self.status = core.current_status()
        self.setStyleSheet(QSS)
        self.setWindowTitle("授权信息" if manage else "软件激活")
        self.resize(720, 520)
        self.setModal(True)
        self._build()
        self._refresh()

    # ---------------- 构建 ----------------
    def _build(self):
        root = QWidget(objectName="root")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        self.lbl_title = QLabel("软件激活", objectName="title")
        layout.addWidget(self.lbl_title)

        self.lbl_status = QLabel("", objectName="hint")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        layout.addWidget(QLabel("本机机器码（发给软件提供方）", objectName="hint"))
        row = QHBoxLayout()
        self.edit_machine = QLineEdit()
        self.edit_machine.setReadOnly(True)
        self.edit_machine.setCursorPosition(0)
        row.addWidget(self.edit_machine, 1)
        btn_copy = QPushButton("复制机器码")
        btn_copy.clicked.connect(self._copy_machine)
        row.addWidget(btn_copy)
        layout.addLayout(row)

        self.lbl_machine_error = QLabel("", objectName="bad")
        self.lbl_machine_error.setWordWrap(True)
        self.lbl_machine_error.hide()
        layout.addWidget(self.lbl_machine_error)

        layout.addSpacing(4)
        layout.addWidget(
            QLabel(
                "把机器码发给提供方，收到激活码后粘贴到下面，点「激活」。"
                "激活码与本机绑定，换机器需要重新申请。",
                objectName="hint",
            )
        )
        self.edit_code = QPlainTextEdit()
        self.edit_code.setPlaceholderText("粘贴激活码（一整段，含 DS1- 开头）")
        self.edit_code.setFixedHeight(110)
        layout.addWidget(self.edit_code)

        self.lbl_result = QLabel("", objectName="hint")
        self.lbl_result.setWordWrap(True)
        layout.addWidget(self.lbl_result)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.reject)
        self.btn_activate = QPushButton("激活", objectName="primary")
        self.btn_activate.clicked.connect(self._on_activate)
        buttons.addWidget(self.btn_close)
        buttons.addWidget(self.btn_activate)
        layout.addLayout(buttons)

    # ---------------- 状态 ----------------
    def _refresh(self):
        machine = core.machine_code_safe()
        if machine:
            self.edit_machine.setText(pretty_machine_code(machine))
        else:
            self.edit_machine.setText("")
            self.lbl_machine_error.setText(
                "读取本机机器码失败，请确认系统 WMI 服务正常，"
                "或在 PowerShell 中执行：Get-CimInstance Win32_ComputerSystemProduct"
            )
            self.lbl_machine_error.show()

        status = self.status
        if status.active:
            self.lbl_status.setObjectName("good")
            text = f"已激活 · {status.message}"
            self.btn_activate.setText("更新激活码")
        elif status.state == "none":
            self.lbl_status.setObjectName("bad")
            text = "本机尚未激活，需要激活码才能使用。"
            self.btn_activate.setText("激活")
        else:
            self.lbl_status.setObjectName("bad")
            text = status.message
            self.btn_activate.setText("激活")
        self.lbl_status.setText(text)
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)

        if self.manage:
            self.lbl_title.setText("授权信息")
            self.btn_close.setText("关闭")
        else:
            self.btn_close.setText("退出")

    def _copy_machine(self):
        if not self.edit_machine.text():
            return
        QApplication.clipboard().setText(self.edit_machine.text())
        self.lbl_result.setText("机器码已复制，发给软件提供方即可。")

    # ---------------- 激活 ----------------
    def _on_activate(self):
        code = self.edit_code.toPlainText().strip()
        if not code:
            self.lbl_result.setText("请先粘贴激活码。")
            return
        try:
            status = core.activate(code)
        except core.LicenseError as exc:
            self.lbl_result.setStyleSheet("color: #dc2626;")
            self.lbl_result.setText(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self.lbl_result.setStyleSheet("color: #dc2626;")
            self.lbl_result.setText(f"激活失败：{exc}")
            return

        self.status = status
        self.lbl_result.setStyleSheet("color: #15803d;")
        self.lbl_result.setText("激活成功：" + status.message)
        self.edit_code.clear()
        self._refresh()
        QMessageBox.information(self, "激活成功", status.message)
        self.accept()


def run_activation_gate(parent=None) -> bool:
    """启动门禁：拿到有效授权返回 True，用户放弃则 False。"""
    status = core.current_status()
    if status.active:
        return True

    while True:
        dialog = ActivationDialog(parent, manage=False)
        if dialog.exec() != QDialog.Accepted:
            return False
        if core.current_status().active:
            return True


def show_license_info(parent=None):
    """主界面上「授权」按钮调用的查看/续期窗口。"""
    core.current_status()
    ActivationDialog(parent, manage=True).exec()

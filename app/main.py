# -*- coding: utf-8 -*-
"""程序入口。"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from .ui import MainWindow


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setApplicationName("抖音直播认证主播采集")

    # 没有有效授权就不创建主界面：软件等于用不了
    from .activation import run_activation_gate

    if not run_activation_gate():
        sys.exit(0)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())

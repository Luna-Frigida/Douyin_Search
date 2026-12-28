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
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

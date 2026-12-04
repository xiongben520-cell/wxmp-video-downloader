"""程序入口：高 DPI 设置、单实例检查与主窗口启动。"""

from __future__ import annotations

import sys

from PySide6.QtCore import QSharedMemory, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from app.main_window import MainWindow
from app.theme import apply_theme

SINGLE_INSTANCE_KEY = "wxmp-video-downloader-single-instance"


def main() -> int:
    """启动应用，返回进程退出码。"""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    application = QApplication(sys.argv)
    application.setApplicationName("微信小程序视频下载器")
    application.setOrganizationName("wxmp-video-downloader")
    apply_theme(application)

    # 单实例检查：共享内存对象需保持引用直到程序退出。
    shared_memory = QSharedMemory(SINGLE_INSTANCE_KEY)
    if not shared_memory.create(1):
        QMessageBox.warning(None, "提示", "程序已在运行，请勿重复启动。")
        return 1

    window = MainWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    sys.exit(main())

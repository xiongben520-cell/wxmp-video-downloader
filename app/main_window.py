"""PySide6 主窗口：四区布局、设置弹窗、信号槽串联与状态机。

界面分区：顶部状态区、① 分享链接、② 拦截列表、③ 下载队列、④ 日志。
所有子线程均通过 pyqtSignal 回传数据，子线程不直接操作界面控件。
"""

from __future__ import annotations

import html
import os
import shutil
from datetime import datetime
from enum import Enum
from functools import partial
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices

from app.parser_bridge import LoginThread, ParserBridge
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import certificate, system_proxy
from .config import AppConfig
from .downloader import DownloadThread, build_headers
from .sniffer import CaptureEvent, SnifferThread

LOG_COLORS = {
    "INFO": "#d4d4d4",
    "OK": "#4ec9b0",
    "WARN": "#ce9178",
    "ERROR": "#f44747",
}


class AppState(Enum):
    """应用状态机。"""

    UNINITIALIZED = "未初始化"
    READY = "待监测"
    MONITORING = "监测中"
    CAPTURED = "已捕获"


def wechat_cache_path() -> Path:
    """返回微信小程序网络缓存目录路径。"""
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Tencent" / "WeChat" / "radium" / "web" / "profiles"


class SettingsDialog(QDialog):
    """设置弹窗：过滤规则、下载目录、端口、请求头、证书与缓存操作。"""

    def __init__(
        self,
        config: AppConfig,
        parent: Optional[QWidget] = None,
        log_callback: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(620)
        self._config = config
        self._log = log_callback

        self.edit_include = QLineEdit(",".join(config.url_include))
        self.edit_exclude = QLineEdit(",".join(config.url_exclude))
        self.edit_body = QLineEdit(",".join(config.body_keywords))
        self.edit_dir = QLineEdit(config.download_dir)
        self.spin_port = QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(config.port)
        self.edit_referer = QLineEdit(config.header_referer)
        self.edit_ua = QLineEdit(config.header_ua)
        self.check_range = QCheckBox("下载时添加 Range: bytes=0-")
        self.check_range.setChecked(config.use_range)
        self.check_auto = QCheckBox("捕获后自动下载")
        self.check_auto.setChecked(config.auto_download)
        self.combo_browser = QComboBox()
        self.combo_browser.addItem("不读取浏览器 Cookie", "")
        for name, label in (("chrome", "Chrome"), ("edge", "Edge"), ("firefox", "Firefox")):
            self.combo_browser.addItem(label, name)
        idx = self.combo_browser.findData(config.cookie_browser)
        if idx >= 0:
            self.combo_browser.setCurrentIndex(idx)

        form = QFormLayout()
        form.addRow("URL 包含关键字（逗号分隔）:", self.edit_include)
        form.addRow("URL 不包含关键字（逗号分隔）:", self.edit_exclude)
        form.addRow("响应体关键字（逗号分隔）:", self.edit_body)
        form.addRow("下载目录:", self.edit_dir)
        form.addRow("代理端口:", self.spin_port)
        form.addRow("Referer:", self.edit_referer)
        form.addRow("User-Agent:", self.edit_ua)
        form.addRow("抖音游客Cookie浏览器:", self.combo_browser)
        form.addRow("", self.check_range)
        form.addRow("", self.check_auto)

        dir_button = QPushButton("浏览...")
        dir_button.clicked.connect(self._choose_dir)
        form.addRow("", dir_button)

        certificate_box = QGroupBox("证书与缓存")
        cert_layout = QVBoxLayout(certificate_box)
        info = certificate.certificate_info()
        cert_layout.addWidget(QLabel(f"CA 证书路径: {info['cer']}"))
        cache_layout = QHBoxLayout()
        btn_install = QPushButton("安装证书")
        btn_uninstall = QPushButton("卸载证书")
        btn_clear_cache = QPushButton("清理微信缓存")
        btn_install.clicked.connect(self._install_cert)
        btn_uninstall.clicked.connect(self._uninstall_cert)
        btn_clear_cache.clicked.connect(self._clear_cache)
        cache_layout.addWidget(btn_install)
        cache_layout.addWidget(btn_uninstall)
        cache_layout.addWidget(btn_clear_cache)
        cert_layout.addLayout(cache_layout)
        cert_layout.addWidget(
            QLabel(f"缓存目录: {wechat_cache_path()}\n（首次抓包前建议清理，避免连接复用导致抓不到）")
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addLayout(form)
        root.addWidget(certificate_box)
        root.addWidget(buttons)

    def _write_log(self, message: str, level: str = "INFO") -> None:
        """把设置弹窗内的操作结果写入主窗口日志。"""
        if self._log is not None:
            self._log(message, level)

    @Slot()
    def _choose_dir(self) -> None:
        """选择下载目录。"""
        selected = QFileDialog.getExistingDirectory(
            self, "选择下载目录", self.edit_dir.text() or str(Path.home())
        )
        if selected:
            self.edit_dir.setText(selected)

    @Slot()
    def _install_cert(self) -> None:
        """安装 CA 证书并显示结构化结果。"""
        result = certificate.install()
        self._write_log(result.message, "OK" if result.ok else "ERROR")
        QMessageBox.information(self, "安装证书", result.message)

    @Slot()
    def _uninstall_cert(self) -> None:
        """卸载 CA 证书并显示结构化结果。"""
        result = certificate.uninstall()
        self._write_log(result.message, "OK" if result.ok else "ERROR")
        QMessageBox.information(self, "卸载证书", result.message)

    @Slot()
    def _clear_cache(self) -> None:
        """清理微信小程序网络缓存（需用户确认）。"""
        path = wechat_cache_path()
        if not path.exists():
            message = f"缓存目录不存在，无需清理:\n{path}"
            self._write_log(message, "WARN")
            QMessageBox.information(self, "清理缓存", message)
            return
        answer = QMessageBox.question(
            self,
            "清理缓存",
            f"确认删除以下目录？\n{path}\n\n建议先关闭微信。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            shutil.rmtree(path)
            message = f"已清理微信缓存: {path}"
            self._write_log(message, "OK")
        except Exception as exc:  # noqa: BLE001
            message = f"清理微信缓存失败: {exc}"
            self._write_log(message, "ERROR")
        QMessageBox.information(self, "清理缓存", message)

    def apply_to(self, config: AppConfig) -> None:
        """把界面上的设置写回配置对象。"""
        config.url_include = _split_keywords(self.edit_include.text())
        config.url_exclude = _split_keywords(self.edit_exclude.text())
        config.body_keywords = _split_keywords(self.edit_body.text())
        directory = self.edit_dir.text().strip()
        if directory:
            config.download_dir = directory
        config.port = self.spin_port.value()
        config.header_referer = self.edit_referer.text().strip() or config.header_referer
        config.header_ua = self.edit_ua.text().strip() or config.header_ua
        config.use_range = self.check_range.isChecked()
        config.auto_download = self.check_auto.isChecked()
        config.cookie_browser = str(self.combo_browser.currentData() or "")


def _split_keywords(text: str) -> list[str]:
    """把逗号分隔文本转换为去空的关键字列表。"""
    return [item.strip() for item in (text or "").split(",") if item.strip()]


class MainWindow(QWidget):
    """应用主窗口。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config = AppConfig.load()
        self.sniffer: Optional[SnifferThread] = None
        self._downloads: dict[DownloadThread, dict[str, QWidget]] = {}
        self._initialized = False
        self.state = AppState.UNINITIALIZED
        self.setWindowTitle("微信小程序视频下载器")
        self.resize(1080, 760)
        self._build_ui()
        self._set_state(AppState.UNINITIALIZED)
        self._update_lamps()
        self.log("程序已启动。请在微信中打开并播放目标视频。")

    def _build_ui(self) -> None:
        """构建四区界面。"""
        root = QVBoxLayout(self)

        header = QHBoxLayout()
        title = QLabel("微信小程序视频下载器")
        title.setObjectName("app_title")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #4ec9b0;")
        self.init_lamp = QLabel()
        self.proxy_lamp = QLabel()
        btn_settings = QPushButton("⚙ 设置")
        btn_settings.clicked.connect(self.open_settings)
        header.addWidget(title)
        header.addSpacing(20)
        header.addWidget(self.init_lamp)
        header.addWidget(self.proxy_lamp)
        header.addStretch(1)
        header.addWidget(btn_settings)
        root.addLayout(header)

        root.addWidget(self._build_link_group())
        root.addWidget(self._build_capture_group(), stretch=2)
        root.addWidget(self._build_queue_group(), stretch=2)
        root.addWidget(self._build_log_group(), stretch=1)

    def _build_link_group(self) -> QGroupBox:
        """构建① 分享链接区。"""
        group = QGroupBox("① 分享链接")
        self.link_edit = QLineEdit()
        self.link_edit.setPlaceholderText("抖音/视频号分享链接，或 #小程序://...")
        btn_paste = QPushButton("粘贴链接")
        btn_paste.clicked.connect(self.paste_link)

        self.btn_direct = QPushButton("🔗 直接解析")
        self.btn_direct.setObjectName("btn_primary")
        self.btn_login = QPushButton("视频号登录")
        self.btn_login.setObjectName("btn_ghost")
        self.btn_init = QPushButton("一键初始化")
        self.btn_init.setObjectName("btn_primary")
        self.btn_start = QPushButton("▶ 开始监测")
        self.btn_start.setObjectName("btn_success")
        self.btn_stop = QPushButton("■ 停止")
        self.btn_stop.setObjectName("btn_danger")
        self.btn_direct.clicked.connect(self.direct_parse)
        self.btn_login.clicked.connect(self.login_channels)
        self.btn_init.clicked.connect(self.init_environment)
        self.btn_start.clicked.connect(self.start_monitor)
        self.btn_stop.clicked.connect(self.stop_monitor)

        first = QHBoxLayout()
        first.addWidget(self.link_edit)
        first.addWidget(btn_paste)
        second = QHBoxLayout()
        second.addWidget(self.btn_direct)
        second.addWidget(self.btn_login)
        third = QHBoxLayout()
        third.addWidget(self.btn_init)
        third.addWidget(self.btn_start)
        third.addWidget(self.btn_stop)
        third.addStretch(1)

        layout = QVBoxLayout(group)
        layout.addLayout(first)
        layout.addLayout(second)
        layout.addLayout(third)
        layout.addWidget(
            QLabel(
                "提示：抖音/视频号链接点[直接解析]即自动下载，无需播放；"
                "#小程序:// 口令请点[一键初始化]后用抓包兜底（微信中播放一次）。"
            )
        )
        return group

    def _build_capture_group(self) -> QGroupBox:
        """构建② 拦截列表区。"""
        group = QGroupBox("② 拦截列表（双击行查看完整地址）")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["类型", "真实地址(截断)", "时间", "操作"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.cellDoubleClicked.connect(self.show_full_url)

        btn_download = QPushButton("下载选中项")
        btn_download.clicked.connect(self.download_selected)
        btn_clear = QPushButton("清空列表")
        btn_clear.clicked.connect(self.clear_captures)
        row = QHBoxLayout()
        row.addWidget(btn_download)
        row.addWidget(btn_clear)
        row.addStretch(1)

        layout = QVBoxLayout(group)
        layout.addWidget(self.table)
        layout.addLayout(row)
        return group

    def _build_queue_group(self) -> QGroupBox:
        """构建③ 下载队列区。"""
        group = QGroupBox("③ 下载队列")
        self.queue_widget = QWidget()
        self.queue_layout = QVBoxLayout(self.queue_widget)
        self.queue_layout.setAlignment(Qt.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.queue_widget)
        layout = QVBoxLayout(group)
        layout.addWidget(scroll)
        return group

    def _build_log_group(self) -> QGroupBox:
        """构建④ 日志区。"""
        group = QGroupBox("④ 日志")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1000)
        btn_clear = QPushButton("清空日志")
        btn_clear.clicked.connect(self.clear_log)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn_clear)
        layout = QVBoxLayout(group)
        layout.addWidget(self.log_view)
        layout.addLayout(row)
        return group

    def log(self, message: str, level: str = "INFO") -> None:
        """向日志区追加带时间戳与级别的记录。"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        color = LOG_COLORS.get(level, LOG_COLORS["INFO"])
        safe = html.escape(str(message))
        self.log_view.appendHtml(
            f'<span style="color:#7a7a7a">{timestamp}</span> '
            f'<span style="color:{color}">[{level}]</span> {safe}'
        )

    def clear_log(self) -> None:
        """清空日志区。"""
        self.log_view.clear()

    def _set_lamp(self, label: QLabel, ok: bool, text: str) -> None:
        """设置状态灯的显示。"""
        color = "#4ec9b0" if ok else "#f44747"
        label.setText(f'<span style="color:{color}">●</span> {html.escape(text)}')

    def _update_lamps(self) -> None:
        """刷新顶部两个状态灯。"""
        self._set_lamp(
            self.init_lamp,
            self._initialized,
            "证书已就绪" if self._initialized else "未初始化",
        )
        proxy = system_proxy.current()
        enabled = int(proxy.get("proxy_enable", 0)) == 1
        self._set_lamp(self.proxy_lamp, enabled, "代理已启用" if enabled else "代理关闭")

    def _set_state(self, state: AppState) -> None:
        """更新状态机与按钮可用性。"""
        self.state = state
        running = self.sniffer is not None and self.sniffer.isRunning()
        self.btn_init.setEnabled(not running)
        self.btn_start.setEnabled(not running and state in (AppState.READY, AppState.CAPTURED))
        self.btn_stop.setEnabled(running)
        self.log(f"状态切换: {state.value}")

    @Slot()
    def paste_link(self) -> None:
        """从剪贴板粘贴分享链接。"""
        from PySide6.QtWidgets import QApplication

        text = QApplication.clipboard().text().strip()
        if not text:
            self.log("剪贴板为空。", "WARN")
            return
        self.link_edit.setText(text)
        if text.startswith("#小程序://"):
            self.log("已粘贴小程序口令：请用[一键初始化]+抓包兜底。", "OK")
        else:
            self.log("已粘贴链接，可点[直接解析]。", "OK")

    @Slot()
    def direct_parse(self) -> None:
        """直接解析模式：粘贴抖音/视频号链接 → 引擎解析 → 自动下载。"""
        text = self.link_edit.text().strip()
        if not text:
            self.log("请先粘贴链接。", "WARN")
            return
        if getattr(self, "_parse_bridge", None) is not None and self._parse_bridge.isRunning():
            self.log("上一次解析仍在进行，请稍候。", "WARN")
            return
        from engine.contracts import ParseOptions

        options = ParseOptions(
            prefer_quality=getattr(self.config, "prefer_quality", "") or "",
            cookie_browser=getattr(self.config, "cookie_browser", "") or "",
        )
        self._parse_bridge = ParserBridge(text, options, self)
        self._parse_bridge.parsed.connect(self.on_parsed)
        self._parse_bridge.parse_error.connect(lambda m: self.log(m, "ERROR"))
        self._parse_bridge.start()
        self.btn_direct.setEnabled(False)
        self.log("正在直接解析链接…", "INFO")

    @Slot(object)
    def on_parsed(self, result: object) -> None:
        """处理直接解析结果（运行于主线程）。"""
        self.btn_direct.setEnabled(True)
        from engine.contracts import ParseResult

        if not isinstance(result, ParseResult):
            return
        if result.need_capture:
            self.log(result.message, "WARN")
            return
        if not result.ok:
            self.log(result.message, "ERROR" if not result.need_login else "WARN")
            if result.need_login:
                self.log("提示：视频号可点[视频号登录]扫码；抖音可在设置中提供 Cookie。", "INFO")
            return

        # 视频号直链候选 / 抖音媒体候选 → 自动下载（直链有有效期，立即下载）
        candidates = list(result.media_urls)
        if candidates:
            self.log(f"{result.message}（候选 {len(candidates)} 个）", "OK")
            for candidate in candidates:
                self.start_download(candidate.url, headers=candidate.headers)
        elif result.local_files:
            self.log(f"{result.message}：{'、'.join(result.local_files)}", "OK")
        else:
            self.log(result.message, "WARN")

    @Slot()
    def login_channels(self) -> None:
        """视频号扫码登录（弹出浏览器，阻塞子线程）。"""
        if getattr(self, "_login_thread", None) is not None and self._login_thread.isRunning():
            self.log("登录窗口已打开，请完成扫码。", "WARN")
            return
        self._login_thread = LoginThread(parent=self)
        self._login_thread.login_done.connect(self._on_login_done)
        self._login_thread.start()
        self.log("正在打开元宝登录窗口，请用微信扫码…", "INFO")

    @Slot(bool, str)
    def _on_login_done(self, ok: bool, message: str) -> None:
        self.log(message, "OK" if ok else "WARN")
        if ok:
            self.config.wx_logged_in = True

    @Slot()
    def init_environment(self) -> None:
        """一键初始化：确保 CA 证书、安装证书、启用代理并启动抓包。"""
        self.log("开始初始化：检查 CA 证书...")
        ensured = certificate.ensure_ca()
        self.log(ensured.message, "OK" if ensured.ok else "ERROR")
        if not ensured.ok:
            return

        checked = certificate.is_installed()
        if not checked.ok:
            self.log(checked.message, "ERROR")
            return
        if checked.installed:
            self.log(checked.message, "OK")
        else:
            result = certificate.install()
            self.log(result.message, "OK" if result.ok and result.installed else "ERROR")
            if not (result.ok and result.installed):
                return

        proxy = system_proxy.enable(self.config.port)
        self.log(proxy.message, "OK" if proxy.ok else "ERROR")
        if not proxy.ok:
            return

        self._initialized = True
        self.config.cert_installed = True
        self._update_lamps()
        self._set_state(AppState.READY)
        self.log("初始化完成，正在启动抓包。请在微信中播放视频。", "OK")
        self.start_monitor()

    @Slot()
    def start_monitor(self) -> None:
        """启动 mitmproxy 抓包线程。"""
        if self.sniffer is not None and self.sniffer.isRunning():
            self.log("抓包已经在运行。", "WARN")
            return
        self.sniffer = SnifferThread(
            self.config.port,
            self.config.url_include,
            self.config.url_exclude,
            self.config.body_keywords,
            self,
        )
        self.sniffer.captured.connect(self.on_captured)
        self.sniffer.error.connect(lambda message: self.log(message, "ERROR"))
        self.sniffer.started_ok.connect(
            lambda: self.log(f"抓包已启动，监听 127.0.0.1:{self.config.port}", "OK")
        )
        self.sniffer.start()
        self._set_state(AppState.MONITORING)

    @Slot()
    def stop_monitor(self) -> None:
        """停止抓包并关闭系统代理。"""
        if self.sniffer is not None and self.sniffer.isRunning():
            self.sniffer.stop()
            self.sniffer.wait(5000)
            self.log("抓包已停止。", "OK")
        self.sniffer = None
        proxy = system_proxy.disable()
        self.log(proxy.message, "OK" if proxy.ok else "ERROR")
        self._update_lamps()
        self._set_state(AppState.READY if self._initialized else AppState.UNINITIALIZED)

    @Slot(object)
    def on_captured(self, event: object) -> None:
        """处理抓包线程发来的捕获事件。"""
        if not isinstance(event, CaptureEvent):
            return
        self._add_capture_row(event)
        self.log(f"捕获到{event.kind}: {event.url[:180]}", "OK")
        self._set_state(AppState.CAPTURED)
        if self.config.auto_download and event.url:
            self.start_download(event.url)

    def _add_capture_row(self, event: CaptureEvent) -> None:
        """向拦截列表插入一行。"""
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(event.kind))
        display = event.url if len(event.url) <= 110 else event.url[:107] + "..."
        url_item = QTableWidgetItem(display)
        url_item.setData(Qt.UserRole, event.url)
        url_item.setToolTip(event.url)
        self.table.setItem(row, 1, url_item)
        self.table.setItem(row, 2, QTableWidgetItem(event.time))
        button = QPushButton("下载")
        button.clicked.connect(lambda _checked=False, url=event.url: self.start_download(url))
        self.table.setCellWidget(row, 3, button)

    @Slot(int, int)
    def show_full_url(self, row: int, _column: int) -> None:
        """双击行显示完整 URL 与相关信息。"""
        item = self.table.item(row, 1)
        if item is None:
            return
        full_url = str(item.data(Qt.UserRole) or item.text())
        QMessageBox.information(self, "完整地址", full_url)

    @Slot()
    def download_selected(self) -> None:
        """手动下载当前选中行。"""
        row = self.table.currentRow()
        if row < 0:
            self.log("请先选择一条拦截记录。", "WARN")
            return
        item = self.table.item(row, 1)
        if item is None:
            return
        self.start_download(str(item.data(Qt.UserRole) or item.text()))

    @Slot()
    def clear_captures(self) -> None:
        """清空拦截列表。"""
        self.table.setRowCount(0)
        self.log("拦截列表已清空。")

    def start_download(self, url: str, headers: Optional[dict] = None) -> None:
        """创建并启动一个下载线程。headers 非空时覆盖默认请求头。"""
        if not url:
            return
        merged = build_headers(
            self.config.header_referer, self.config.header_ua, self.config.use_range
        )
        for key, value in (headers or {}).items():
            if value:  # 候选专属头（Referer/UA）覆盖默认值；空值忽略
                merged[key] = value
        thread = DownloadThread(url, self.config.download_dir, merged, self)
        row_widgets = self._make_download_row(url, thread)
        self._downloads[thread] = row_widgets
        thread.progress.connect(partial(self._on_progress, thread))
        thread.finished_file.connect(partial(self._on_finished, thread))
        thread.failed.connect(partial(self._on_failed, thread))
        thread.pause_changed.connect(partial(self._on_pause_changed, thread))
        thread.start()
        self.log(f"加入下载队列: {url[:150]}")

    def _make_download_row(self, url: str, thread: DownloadThread) -> dict[str, QWidget]:
        """为下载任务创建进度条与控制按钮。"""
        widget = QWidget()
        column = QVBoxLayout(widget)
        label = QLabel(url if len(url) <= 110 else url[:107] + "...")
        label.setToolTip(url)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)
        status = QLabel("排队中")
        button_pause = QPushButton("暂停")
        button_dir = QPushButton("打开目录")
        controls = QHBoxLayout()
        controls.addWidget(button_pause)
        controls.addWidget(button_dir)
        controls.addStretch(1)
        column.addWidget(label)
        column.addWidget(bar)
        column.addWidget(status)
        column.addLayout(controls)
        self.queue_layout.addWidget(widget)

        button_pause.clicked.connect(
            lambda _checked=False, target=thread: target.toggle_pause()
        )
        button_dir.clicked.connect(
            lambda _checked=False, target=thread: self.open_download_dir(target)
        )
        return {
            "widget": widget,
            "bar": bar,
            "status": status,
            "pause": button_pause,
            "dir": button_dir,
        }

    def _on_progress(self, thread: DownloadThread, done: int, total: int, _url: str) -> None:
        """处理下载进度信号（运行于主线程）。"""
        widgets = self._downloads.get(thread)
        if widgets is None:
            return
        bar = widgets["bar"]
        assert isinstance(bar, QProgressBar)
        if total > 0:
            bar.setRange(0, total)
            bar.setValue(min(done, total))
            widgets["status"].setText(f"下载中 {done}/{total} 字节")
        else:
            bar.setRange(0, 0)
            widgets["status"].setText(f"下载中 {done} 字节")

    def _on_finished(self, thread: DownloadThread, path: str) -> None:
        """处理下载完成信号。"""
        widgets = self._downloads.get(thread)
        if widgets is None:
            return
        bar = widgets["bar"]
        assert isinstance(bar, QProgressBar)
        bar.setRange(0, 100)
        bar.setValue(100)
        widgets["status"].setText(f"完成: {Path(path).name}")
        widgets["pause"].setEnabled(False)
        self.log(f"下载完成: {path}", "OK")
        thread.wait(100)

    def _on_failed(self, thread: DownloadThread, message: str) -> None:
        """处理下载失败信号。"""
        widgets = self._downloads.get(thread)
        if widgets is not None:
            widgets["status"].setText("失败")
            widgets["pause"].setEnabled(False)
        self.log(f"下载失败: {message}", "ERROR")
        thread.wait(100)

    def _on_pause_changed(self, thread: DownloadThread, paused: bool) -> None:
        """处理暂停状态变化信号。"""
        widgets = self._downloads.get(thread)
        if widgets is None:
            return
        widgets["pause"].setText("继续" if paused else "暂停")
        widgets["status"].setText("已暂停" if paused else "下载中")

    @Slot()
    def open_settings(self) -> None:
        """打开设置弹窗并保存修改。"""
        dialog = SettingsDialog(self.config, self, log_callback=self.log)
        if dialog.exec() == QDialog.Accepted:
            dialog.apply_to(self.config)
            try:
                self.config.save()
            except OSError as exc:
                self.log(f"保存配置失败: {exc}", "ERROR")
            self.log("设置已保存。若修改端口请重新启动监测。", "OK")

    @Slot()
    def open_download_dir(self, thread: DownloadThread) -> None:
        """打开下载目录。"""
        directory = Path(self.config.download_dir)
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def closeEvent(self, event: object) -> None:
        """退出时停止线程、还原代理并保存配置（保证不吞异常）。"""
        self.log("正在退出，清理资源...")
        try:
            if self.sniffer is not None and self.sniffer.isRunning():
                self.sniffer.stop()
                self.sniffer.wait(5000)
        except Exception as exc:  # noqa: BLE001
            self.log(f"停止抓包失败: {exc}", "ERROR")
        try:
            for thread in list(self._downloads):
                if thread.isRunning():
                    thread.cancel()
                    thread.wait(3000)
        except Exception as exc:  # noqa: BLE001
            self.log(f"停止下载任务失败: {exc}", "ERROR")
        finally:
            try:
                result = system_proxy.restore()
                self.log(result.message, "OK" if result.ok else "ERROR")
            except Exception as exc:  # noqa: BLE001
                self.log(f"还原系统代理时发生异常: {exc}", "ERROR")
            try:
                self.config.save()
            except Exception as exc:  # noqa: BLE001
                self.log(f"保存配置失败: {exc}", "ERROR")
            event.accept()  # type: ignore[attr-defined]

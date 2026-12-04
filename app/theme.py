"""统一深色主题：集中定义配色与 QSS，避免在业务代码里散落样式字符串。

设计目标（小幅美化，不改变控件结构与交互）：
- 深色专业风格，降低长时间盯屏疲劳
- 主/次按钮分层：初始化=主色，开始监测=成功色，停止=危险色
- 状态灯使用更醒目的青绿/红色
- 表格、日志、分组框增加层次与留白
"""

from __future__ import annotations

# 语义色板（与 main_window.LOG_COLORS 保持一致）
COLOR_BG = "#1e1e1e"
COLOR_PANEL = "#252526"
COLOR_PANEL_ALT = "#2d2d30"
COLOR_BORDER = "#3c3c40"
COLOR_TEXT = "#d4d4d4"
COLOR_TEXT_MUTED = "#9d9d9d"
COLOR_ACCENT = "#0e639c"          # 主按钮蓝
COLOR_ACCENT_HOVER = "#1177bb"
COLOR_SUCCESS = "#2e7d5b"         # 开始监测绿
COLOR_SUCCESS_HOVER = "#37916a"
COLOR_DANGER = "#a12626"          # 停止红
COLOR_DANGER_HOVER = "#bd3030"
COLOR_GOOD = "#4ec9b0"            # 状态灯亮
COLOR_BAD = "#f44747"

STYLESHEET = f"""
* {{
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
    color: {COLOR_TEXT};
}}

QWidget {{
    background-color: {COLOR_BG};
}}

QGroupBox {{
    background-color: {COLOR_PANEL};
    border: 1px solid {COLOR_BORDER};
    border-radius: 6px;
    margin-top: 12px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 4px;
    color: {COLOR_GOOD};
    font-size: 13px;
    font-weight: 700;
}}

QLabel {{
    color: {COLOR_TEXT};
    padding: 1px 0;
}}

QLineEdit, QSpinBox {{
    background-color: {COLOR_PANEL_ALT};
    border: 1px solid {COLOR_BORDER};
    border-radius: 4px;
    padding: 5px 7px;
    selection-background-color: {COLOR_ACCENT};
}}
QLineEdit:focus, QSpinBox:focus {{
    border: 1px solid {COLOR_ACCENT_HOVER};
}}

QPushButton {{
    background-color: {COLOR_PANEL_ALT};
    border: 1px solid {COLOR_BORDER};
    border-radius: 4px;
    padding: 6px 14px;
    min-height: 20px;
}}
QPushButton:hover {{ background-color: #3a3a3e; }}
QPushButton:pressed {{ background-color: #222225; }}
QPushButton:disabled {{ color: #6a6a6a; border-color: #333336; }}

QPushButton#btn_primary {{
    background-color: {COLOR_ACCENT};
    border: 1px solid {COLOR_ACCENT};
    color: #ffffff;
    font-weight: 700;
}}
QPushButton#btn_primary:hover {{ background-color: {COLOR_ACCENT_HOVER}; }}
QPushButton#btn_primary:pressed {{ background-color: #0a4f78; }}

QPushButton#btn_success {{
    background-color: {COLOR_SUCCESS};
    border: 1px solid {COLOR_SUCCESS};
    color: #ffffff;
    font-weight: 700;
}}
QPushButton#btn_success:hover {{ background-color: {COLOR_SUCCESS_HOVER}; }}
QPushButton#btn_success:pressed {{ background-color: #25634a; }}

QPushButton#btn_danger {{
    background-color: {COLOR_DANGER};
    border: 1px solid {COLOR_DANGER};
    color: #ffffff;
    font-weight: 700;
}}
QPushButton#btn_danger:hover {{ background-color: {COLOR_DANGER_HOVER}; }}
QPushButton#btn_danger:pressed {{ background-color: #7d1d1d; }}

QTableWidget {{
    background-color: {COLOR_PANEL_ALT};
    alternate-background-color: {COLOR_PANEL};
    border: 1px solid {COLOR_BORDER};
    border-radius: 4px;
    gridline-color: {COLOR_BORDER};
    selection-background-color: #094771;
}}
QHeaderView::section {{
    background-color: {COLOR_PANEL_ALT};
    color: {COLOR_TEXT_MUTED};
    border: 0;
    border-bottom: 1px solid {COLOR_BORDER};
    padding: 5px 4px;
    font-weight: 600;
}}

QPlainTextEdit {{
    background-color: #1a1a1a;
    border: 1px solid {COLOR_BORDER};
    border-radius: 4px;
    font-family: Consolas, "Microsoft YaHei UI", monospace;
}}

QProgressBar {{
    background-color: {COLOR_PANEL_ALT};
    border: 1px solid {COLOR_BORDER};
    border-radius: 4px;
    height: 16px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {COLOR_ACCENT};
    border-radius: 3px;
}}

QScrollArea {{ border: 0; }}
QScrollBar:vertical {{
    background: {COLOR_BG};
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #4a4a4d;
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: #5a5a5e; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QCheckBox {{ spacing: 6px; padding: 2px 0; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border: 1px solid {COLOR_BORDER};
    border-radius: 3px;
    background: {COLOR_PANEL_ALT};
}}
QCheckBox::indicator:checked {{
    background: {COLOR_ACCENT};
    border: 1px solid {COLOR_ACCENT_HOVER};
}}

QDialog {{ background-color: {COLOR_BG}; }}
QMessageBox {{ background-color: {COLOR_BG}; }}
"""


def apply_theme(app: object) -> None:
    """把统一主题应用到 QApplication 实例。

    参数使用 object 类型以避免模块强依赖 PySide6（离线导入测试更稳）。
    """
    app.setStyleSheet(STYLESHEET)  # type: ignore[attr-defined]

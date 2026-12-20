"""Tema do AceClip: cinza escuro com detalhes em laranja dourado.

As cores ficam aqui; widgets que desenham à mão (timeline, miniaturas) usam as mesmas.
Texto sobre o dourado é escuro (branco sobre laranja fica ilegível).
"""

BACKGROUND = "#141518"
PANEL = "#1e2024"
RAISED = "#2a2d33"
HOVER = "#343840"
BORDER = "#34373e"
TEXT = "#ececee"
MUTED = "#9a9ea7"
DISABLED = "#62666e"
ACCENT = "#f2a81d"
ACCENT_HOVER = "#ffbb3d"
ACCENT_TEXT = "#1b1408"

VIDEO_CLIP = "#35455e"
AUDIO_CLIP = "#2b463c"

WINDOW_STYLESHEET = f"""
QMainWindow, QWidget {{ background: {BACKGROUND}; color: {TEXT}; }}
QWidget#panel {{ background: {PANEL}; border-radius: 8px; }}
QWidget#panel QWidget {{ background: {PANEL}; }}
QPushButton {{
    background: {RAISED}; border: 1px solid transparent; border-radius: 6px; padding: 6px 12px;
}}
QWidget#panel QPushButton {{ background: {RAISED}; }}
QPushButton:hover, QWidget#panel QPushButton:hover {{ background: {HOVER}; }}
QPushButton:focus, QWidget#panel QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled, QWidget#panel QPushButton:disabled {{ color: {DISABLED}; }}
QPushButton:checked, QWidget#panel QPushButton:checked {{
    background: {RAISED}; border-color: {ACCENT}; color: {ACCENT};
}}
QPushButton#primary, QWidget#panel QPushButton#primary {{
    background: {ACCENT}; color: {ACCENT_TEXT}; font-weight: 600;
}}
QPushButton#primary:hover, QWidget#panel QPushButton#primary:hover {{
    background: {ACCENT_HOVER};
}}
QPushButton#primary:disabled, QWidget#panel QPushButton#primary:disabled {{
    background: {RAISED}; color: {DISABLED};
}}
QListWidget, QWidget#panel QListWidget {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; outline: 0;
}}
QListWidget::item {{ padding: 6px; border-radius: 6px; border: 1px solid transparent; }}
QListWidget::item:hover {{ background: {RAISED}; }}
QListWidget::item:selected {{ background: {RAISED}; border-color: {ACCENT}; color: {TEXT}; }}
/* QSpinBox fica sem borda própria: qualquer regra de borda apaga as setas no Fusion. */
QLineEdit, QComboBox {{
    background: {RAISED}; border: 1px solid {BORDER}; border-radius: 5px; padding: 4px 6px;
    selection-background-color: {ACCENT}; selection-color: {ACCENT_TEXT};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QMenuBar {{ background: {PANEL}; padding: 4px 6px; }}
QMenuBar::item {{ background: transparent; padding: 6px 10px; border-radius: 5px; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QMenu::item {{ padding: 6px 24px; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {HOVER}; }}
QMenu::item:disabled {{ color: {DISABLED}; }}
QStatusBar {{ background: {BACKGROUND}; color: {MUTED}; }}
QSlider::groove:horizontal {{ background: {RAISED}; height: 4px; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {TEXT}; width: 12px; margin: -5px 0; border-radius: 6px;
}}
QSlider::handle:horizontal:disabled {{ background: {DISABLED}; }}
QSlider::sub-page:horizontal:disabled {{ background: {DISABLED}; }}
QProgressBar {{
    background: {RAISED}; border: 0; border-radius: 5px; text-align: center; color: {TEXT};
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; }}
QSplitter::handle {{ background: {BACKGROUND}; }}
QSplitter::handle:horizontal {{ width: 6px; }}
QSplitter::handle:vertical {{ height: 6px; }}
QScrollArea {{ border: 0; }}
QTabWidget::pane {{ border: 0; }}
QTabBar::tab {{
    background: {PANEL}; color: {MUTED}; padding: 6px 14px; margin-right: 2px;
    border-top-left-radius: 6px; border-top-right-radius: 6px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QScrollBar:horizontal {{ background: {PANEL}; height: 12px; }}
QScrollBar:vertical {{ background: {PANEL}; width: 12px; }}
QScrollBar::handle {{ background: {HOVER}; border-radius: 5px; min-width: 30px; min-height: 30px; }}
QScrollBar::handle:hover {{ background: {ACCENT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
"""

TITLE_STYLE = f"font-size: 30px; font-weight: 700; color: {ACCENT};"
HEADING_STYLE = "font-size: 14px; font-weight: 600;"
MUTED_STYLE = f"color: {MUTED};"

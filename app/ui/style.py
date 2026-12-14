"""Estilo visual compartilhado pelas telas."""

WINDOW_STYLESHEET = (
    "QMainWindow,QWidget{background:#171a20;color:#edf0f5;} "
    "QPushButton{padding:10px 16px;background:#343c4b;border:0;border-radius:7px;} "
    "QPushButton:hover{background:#3f4859;} "
    "QPushButton:disabled{color:#7d8696;} "
    "QListWidget{background:#1f232b;border:1px solid #3a4250;border-radius:8px;} "
    "QListWidget::item{padding:8px;} "
    "QListWidget::item:selected{background:#2f3a4f;} "
    "QMenuBar::item:selected,QMenu::item:selected{background:#343c4b;}"
)

TITLE_STYLE = "font-size: 30px; font-weight: 700;"
HEADING_STYLE = "font-size: 18px; font-weight: 600;"
MUTED_STYLE = "color:#aab2c0;"

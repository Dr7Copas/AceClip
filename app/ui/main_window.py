from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

WINDOW_STYLESHEET = (
    "QMainWindow,QWidget{background:#171a20;color:#edf0f5;} "
    "QPushButton{padding:10px;background:#343c4b;border:0;border-radius:7px;} "
    "QPushButton:disabled{color:#aab2c0;}"
)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AceClip")
        self.resize(1280, 800)
        self.setMinimumSize(960, 600)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(36, 28, 36, 28)
        heading = QHBoxLayout()
        title = QLabel("AceClip")
        title.setStyleSheet("font-size: 30px; font-weight: 700;")
        heading.addWidget(title)
        heading.addStretch()
        layout.addLayout(heading)
        intro = QLabel("O que você deseja criar?")
        intro.setStyleSheet("font-size: 22px; font-weight: 600;")
        layout.addWidget(intro)
        cards = QHBoxLayout()
        for name, description in [
            ("Gameplay Clips", "Encontre momentos importantes e crie clipes."),
            ("Music Edits", "Monte vídeos sincronizados com música."),
            ("Manual Editor", "Edite em uma timeline multipista."),
        ]:
            card = QFrame()
            card.setStyleSheet("background:#252a35; border:1px solid #3a4250; border-radius:12px;")
            box = QVBoxLayout(card)
            label = QLabel(name)
            label.setStyleSheet("font-size:18px; font-weight:600;")
            detail = QLabel(description)
            detail.setWordWrap(True)
            button = QPushButton("Em desenvolvimento")
            button.setEnabled(False)
            box.addWidget(label)
            box.addWidget(detail)
            box.addStretch()
            box.addWidget(button)
            cards.addWidget(card)
        layout.addLayout(cards)
        note = QLabel(
            "Fundação inicial: os módulos de edição, análise e renderização "
            "serão implementados por etapas."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#aab2c0;")
        layout.addWidget(note)
        layout.addStretch()
        self.setCentralWidget(root)
        self.setStyleSheet(WINDOW_STYLESHEET)

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QDialog, QFrame, QLabel, QPushButton, QVBoxLayout


class AboutWindow(QDialog):
    """Application information dialog."""

    def __init__(self, data, logo_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About")
        self.setMinimumSize(500, 300)

        layout = QVBoxLayout(self)

        logo_label = QLabel()
        pixmap = QPixmap(logo_path).scaled(
            100,
            100,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        logo_label.setPixmap(pixmap)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo_label)

        description_label = QLabel(f"<b>{data['description']}</b>")
        description_label.setWordWrap(True)
        description_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(description_label)

        self._add_separator(layout)
        self._add_text(layout, "Package", data["package"])
        self._add_text(layout, "Program", data["program_name"])
        self._add_text(layout, "Version", data["version"])
        self._add_text(layout, "Author", data["author"])
        self._add_link(layout, "Email", f"mailto:{data['email']}", data["email"])

        self._add_separator(layout)
        self._add_link(layout, "Source", data["url_source"])
        self._add_link(layout, "Documentation", data["url_doc"])
        self._add_link(layout, "Funding", data["url_funding"])
        self._add_link(layout, "Bugs", data["url_bugs"])

        ok_button = QPushButton("OK")
        ok_button.clicked.connect(self.accept)
        layout.addWidget(ok_button)

    @staticmethod
    def _add_separator(layout):
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(separator)

    @staticmethod
    def _add_text(layout, label, value):
        item = QLabel(f"{label}: {value}")
        item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(item)

    @staticmethod
    def _add_link(layout, label, url, text=None):
        text = text or url
        item = QLabel(f'{label}: <a href="{url}">{text}</a>')
        item.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        item.setOpenExternalLinks(True)
        layout.addWidget(item)


def show_about_window(data, logo_path):
    dialog = AboutWindow(data, logo_path)
    return dialog.exec()

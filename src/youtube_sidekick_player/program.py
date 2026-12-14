#!/usr/bin/env python3
"""A minimal YouTube queue player with Ubuntu system tray controls."""

import os
import re
import sys
import time
import json
import signal
import platform
import subprocess
from urllib.parse import parse_qs, urlparse
import youtube_sidekick_player as about


# Some Ubuntu graphics stacks (especially virtualized or hybrid-GPU systems)
# repeatedly fail to create Chromium's EGL shared context. Force QtWebEngine to
# render without GPU acceleration before importing/initializing QtWebEngine.
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --disable-gpu-compositing"
)

from PyQt6.QtCore import Qt, QTimer, QUrl, QUrlQuery, QPoint, QSize
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPalette, QPixmap, QPolygon, QShortcut
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QTableWidget,
    QTableWidgetItem,
    QHBoxLayout,
)
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView

import youtube_sidekick_player.about as about
import youtube_sidekick_player.modules.configure as configure 
from youtube_sidekick_player.modules.resources import resource_path

from youtube_sidekick_player.modules.wabout    import show_about_window
from youtube_sidekick_player.desktop import create_desktop_file, create_desktop_directory, create_desktop_menu


DIR_PATH   = os.path.join( os.path.expanduser("~"), ".config", about.__package__)
QUEUE_PATH = os.path.join(DIR_PATH, "queue.json")

# ---------- Path to config file ----------
CONFIG_PATH = os.path.join( os.path.expanduser("~"),
                            ".config", 
                            about.__package__, 
                            "config.json" )

DEFAULT_CONTENT={
    "window_queue_title": "Video Queue",
    "menubar_pause_video": "Pause video",
    "menubar_play_video": "Play video",
    "menubar_previous_video": "Previous video",
    "menubar_next_video": "Next video",
    "menubar_edit_queue": "Edit queue",
    "menubar_add_video": "Add video",
    "menubar_show_player": "Show player",
    "menubar_configure": "🛠️ Configure",
    "menubar_about": "🌟 About",
    "menubar_coffee": "☕ Coffee",
    "menubar_exit": "❌ Exit",
    "column_thumbnail": "Thumbnail",
    "column_title": "Title",
    "column_url": "URL",
    "button_add_url": "Add URL",
    "button_remove_selected": "Remove selected",
    "button_move_up": "Move up",
    "button_move_down": "Move down",
    "button_play_selected": "Play selected",
    "button_pause_current": "Pause current",
    "button_resume_current": "Resume current",
    "button_copy_url": "Copy URL",
    "button_open_browser": "Open in browser",
    "button_paste_clipboard": "Paste URL from clipboard",
    "button_add": "Add",
    "button_cancel": "Cancel",
    "button_ok": "OK",
    "button_yes": "Yes",
    "button_no": "No",
    "dialog_add_video_title": "Add video",
    "dialog_add_video_label": "Public YouTube video URL:",
    "dialog_add_video_placeholder": "https://www.youtube.com/watch?v=…",
    "title_loading": "Loading title…",
    "title_unavailable": "Title unavailable",
    "msg_invalid_url_title": "Invalid URL",
    "msg_invalid_url": "Enter a valid YouTube video URL.",
    "msg_remove_video_title": "Confirm removal",
    "msg_remove_video": "Are you sure you want to remove this video from the queue?\n\n“{title}”",
    "msg_save_queue_error": "Could not save the queue",
    "msg_buffer_stalled_title": "Buffer stalled",
    "msg_buffer_stalled": "The segment did not load while paused. Restarting the stream once.",
    "msg_waiting_buffer_title": "Waiting for buffer",
    "msg_waiting_buffer": "Playback paused while the next segment loads.",
    "msg_video_recovery_title": "Recovering video",
    "msg_video_recovery": "The buffer is empty and playback stopped. Trying to restart the player once.",
    "msg_tray_unavailable_title": "System tray unavailable",
    "msg_tray_unavailable": "This environment does not provide a system tray icon.",
    "tray_tooltip": "YouTube Sidekick Player",
    "window_width": 960,
    "window_height": 600,
    "window_queue_width": 900,
    "window_queue_height": 430,
    "msg_video_added": "Video added"
}

configure.verify_default_config(CONFIG_PATH,default_content=DEFAULT_CONTENT)

CONFIG=configure.load_config(CONFIG_PATH)

# ---------------------------------------

def video_id_from_url(value):
    """Return a YouTube video ID, or None for unsupported URLs."""
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.")
    video_id = None
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/embed/", "/shorts/", "/live/")):
            video_id = parsed.path.split("/")[2]
    if video_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return video_id
    return None


def tray_icon():
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#e62117"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(3, 10, 58, 44, 12, 12)
    painter.setBrush(QColor("white"))
    painter.drawPolygon(QPolygon([QPoint(27, 20), QPoint(27, 44), QPoint(44, 32)]))
    painter.end()
    return QIcon(pixmap)


def show_notification_message(title, message):
    """Show a desktop notification, falling back to the tray balloon."""
    caption = f"⚠️ {title} ⚠️"
    if platform.system() == "Linux":
        try:
            result = subprocess.run(
                ["notify-send", caption, str(message)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if result.returncode == 0:
                return
        except OSError:
            pass

    app = QApplication.instance()
    icon = app.property("tray_icon") if app else None
    if icon:
        icon.showMessage(caption, str(message), QSystemTrayIcon.MessageIcon.Information, 3000)


def show_config_message(parent, icon, title, message):
    dialog = QMessageBox(icon, title, message, QMessageBox.StandardButton.Ok, parent)
    dialog.button(QMessageBox.StandardButton.Ok).setText(CONFIG["button_ok"])
    return dialog.exec()


def prompt_for_video_url(parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle(CONFIG["dialog_add_video_title"])
    dialog.setMinimumWidth(520)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(CONFIG["dialog_add_video_label"]))

    url_input = QLineEdit()
    url_input.setPlaceholderText(CONFIG["dialog_add_video_placeholder"])
    input_row = QHBoxLayout()
    input_row.setContentsMargins(0, 0, 0, 0)
    input_row.addWidget(url_input)
    paste = QToolButton()
    paste.setIcon(QIcon.fromTheme("edit-paste"))
    if paste.icon().isNull():
        paste.setText("📋")
    paste.setAutoRaise(True)
    paste.setIconSize(QSize(18, 18))
    paste.setFixedSize(30, 30)
    paste.setToolTip(CONFIG["button_paste_clipboard"])
    paste.setAccessibleName(CONFIG["button_paste_clipboard"])
    paste.clicked.connect(lambda: url_input.setText(QApplication.clipboard().text()))
    input_row.addWidget(paste)
    layout.addLayout(input_row)

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText(CONFIG["button_add"])
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(CONFIG["button_cancel"])
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    url_input.returnPressed.connect(dialog.accept)
    layout.addWidget(buttons)

    if dialog.exec() == QDialog.DialogCode.Accepted:
        return url_input.text().strip()
    return ""


class WrappedTitleDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        wrapped = QStyleOptionViewItem(option)
        self.initStyleOption(wrapped, index)
        wrapped.features |= QStyleOptionViewItem.ViewItemFeature.WrapText
        wrapped.textElideMode = Qt.TextElideMode.ElideNone
        if index.data(Qt.ItemDataRole.UserRole):
            wrapped.palette.setColor(QPalette.ColorRole.Text, QColor("#e62117"))
            wrapped.palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#e62117"))
        super().paint(painter, wrapped, index)

class QueueWindow(QMainWindow):
    def __init__(self, player):
        super().__init__()
        self.player = player
        
        self.setWindowTitle(CONFIG["window_queue_title"])
        self.resize(CONFIG["window_queue_width"], CONFIG["window_queue_height"])
        
        ## Icon
        # Get base directory for icons
        self.icon_path = resource_path("icons", "logo.svg")
        self.setWindowIcon(QIcon(self.icon_path)) 
        
        
        self.network = QNetworkAccessManager(self)
        self.metadata = {}
        root = QWidget()
        layout = QVBoxLayout(root)
        self.items = QTableWidget(0, 3)
        self.items.setHorizontalHeaderLabels([
            CONFIG["column_thumbnail"], CONFIG["column_title"], CONFIG["column_url"]
        ])
        self.items.verticalHeader().setVisible(False)
        self.items.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.items.setColumnWidth(0, 150)
        self.items.setColumnWidth(1, 260)
        self.items.setColumnWidth(2, 450)
        self.items.setIconSize(QSize(128, 72))
        self.items.setItemDelegateForColumn(1, WrappedTitleDelegate(self.items))
        self.items.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.items.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.items.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.items.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.items.verticalScrollBar().setSingleStep(20)
        self.items.setWordWrap(False)
        self.items.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.items.customContextMenuRequested.connect(self.show_video_context_menu)
        self.items.cellDoubleClicked.connect(
            lambda row, column: (self.items.selectRow(row), self.play_selected())
        )
        layout.addWidget(self.items)
        queue_buttons = QHBoxLayout()
        
        # Add
        add = QPushButton(CONFIG["button_add_url"])
        add.setIcon(QIcon(resource_path("icons", "button_add_green.svg")))
        
        # Remove
        remove = QPushButton(CONFIG["button_remove_selected"])
        remove.setIcon(QIcon(resource_path("icons", "button_remove_red.svg")))
        
        # UP
        up = QPushButton(CONFIG["button_move_up"])
        up.setIcon(QIcon(resource_path("icons", "go-up.svg")))
        
        # DOWN
        down = QPushButton(CONFIG["button_move_down"])
        down.setIcon(QIcon(resource_path("icons", "go-down.svg")))
        
        for button in (add, remove, up, down):
            queue_buttons.addWidget(button)
        
        layout.addLayout(queue_buttons)

        playback_buttons = QHBoxLayout()
        
        # Play
        play = QPushButton(CONFIG["button_play_selected"])
        play.setIcon(QIcon(resource_path("icons", "media-playback-start.svg")))
        
        # Pause
        pause = QPushButton(CONFIG["button_pause_current"])
        pause.setIcon(QIcon(resource_path("icons", "media-playback-pause.svg")))
        
        # Pause
        resume = QPushButton(CONFIG["button_resume_current"])
        resume.setIcon(QIcon(resource_path("icons", "media-playback-start.svg")))
        
        playback_buttons.addWidget(play)
        playback_buttons.addStretch(1)
        playback_buttons.addWidget(pause)
        playback_buttons.addWidget(resume)
        
        layout.addLayout(playback_buttons)
        
        self.setCentralWidget(root)
        add.clicked.connect(self.add_url)
        remove.clicked.connect(self.remove_url)
        play.clicked.connect(self.play_selected)
        pause.clicked.connect(self.player.pause_playback)
        resume.clicked.connect(self.player.resume_playback)
        up.clicked.connect(lambda: self.move_item(-1))
        down.clicked.connect(lambda: self.move_item(1))
        self.refresh()

    def show_video_context_menu(self, position):
        index = self.items.indexAt(position)
        if not index.isValid():
            return
        row = index.row()
        self.items.setCurrentCell(row, index.column())
        url_item = self.items.item(row, 2)
        if url_item is None:
            return
        url = url_item.text()
        menu = QMenu(self)
        copy_action = menu.addAction(CONFIG["button_copy_url"])
        browser_action = menu.addAction(CONFIG["button_open_browser"])
        chosen = menu.exec(self.items.viewport().mapToGlobal(position))
        if chosen == copy_action:
            QApplication.clipboard().setText(url)
        elif chosen == browser_action:
            QDesktopServices.openUrl(QUrl(url))

    def refresh(self):
        self.items.setRowCount(len(self.player.queue))
        for row, url in enumerate(self.player.queue):
            video_id = video_id_from_url(url)
            details = self.metadata.get(url, {})
            thumb = QTableWidgetItem()
            thumb.setSizeHint(QSize(140, 88))
            title = QTableWidgetItem(details.get("title", CONFIG["title_loading"]))
            title.setData(Qt.ItemDataRole.UserRole, row == self.player.index)
            if row == self.player.index:
                font = QFont(title.font())
                font.setBold(True)
                title.setFont(font)
            link = QTableWidgetItem(url)
            link.setToolTip(url)
            self.items.setItem(row, 0, thumb)
            self.items.setItem(row, 1, title)
            self.items.setItem(row, 2, link)
            self.items.setRowHeight(row, 88)
            if details.get("thumbnail"):
                thumb.setIcon(QIcon(details["thumbnail"]))
            elif video_id:
                self.request_metadata(url, video_id)
        if self.player.index >= 0:
            self.items.setCurrentCell(self.player.index, 0)

    def play_selected(self):
        row = self.items.currentRow()
        if row < 0:
            return
        self.player.index = row
        self.player.load_current(autoplay=True)
        self.player.show_player()

    def request_metadata(self, url, video_id):
        details = self.metadata.setdefault(url, {})
        if not details.get("title_requested"):
            details["title_requested"] = True
            endpoint = QUrl("https://www.youtube.com/oembed")
            query = QUrlQuery()
            query.addQueryItem("url", url)
            query.addQueryItem("format", "json")
            endpoint.setQuery(query)
            self.send_metadata_request(endpoint, url, "title")
        if not details.get("thumbnail_requested"):
            details["thumbnail_requested"] = True
            image_url = QUrl(f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg")
            self.send_metadata_request(image_url, url, "thumbnail")

    def send_metadata_request(self, request_url, video_url, kind):
        reply = self.network.get(QNetworkRequest(request_url))
        reply.setProperty("video_url", video_url)
        reply.setProperty("metadata_kind", kind)
        reply.finished.connect(lambda reply=reply: self.metadata_loaded(reply))

    def metadata_loaded(self, reply):
        video_url = reply.property("video_url")
        kind = reply.property("metadata_kind")
        details = self.metadata.setdefault(video_url, {})
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = bytes(reply.readAll())
            if kind == "title":
                try:
                    details["title"] = json.loads(data.decode("utf-8")).get("title", CONFIG["title_unavailable"])
                except (ValueError, UnicodeDecodeError):
                    details["title"] = CONFIG["title_unavailable"]
            elif kind == "thumbnail":
                pixmap = QPixmap()
                if pixmap.loadFromData(data):
                    details["thumbnail"] = pixmap.scaled(
                        128, 72, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                    )
        else:
            details.setdefault("title", CONFIG["title_unavailable"])
        row = next(
            (r for r in range(self.items.rowCount())
             if self.items.item(r, 2) and self.items.item(r, 2).text() == video_url),
            -1,
        )
        if row >= 0:
            if kind == "title":
                self.items.item(row, 1).setText(details.get("title", CONFIG["title_unavailable"]))
            elif details.get("thumbnail"):
                self.items.item(row, 0).setIcon(QIcon(details["thumbnail"]))
        if kind == "title":
            self.player.notify_video_added(video_url, details.get("title", CONFIG["title_unavailable"]))
        reply.deleteLater()

    def add_url(self):
        url = prompt_for_video_url(self)
        if not url:
            return
        self.player.add_video_url(url, self)

    def remove_url(self):
        row = self.items.currentRow()
        if row < 0:
            return
        url_item = self.items.item(row, 2)
        url = url_item.text() if url_item else self.player.queue[row]
        title_item = self.items.item(row, 1)
        title = self.metadata.get(url, {}).get("title")
        if not title and title_item:
            title = title_item.text()
        title = title or CONFIG["title_unavailable"]
        dialog = QMessageBox(
            QMessageBox.Icon.Question,
            CONFIG["msg_remove_video_title"],
            CONFIG["msg_remove_video"].format(title=title),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            self,
        )
        yes_button = dialog.button(QMessageBox.StandardButton.Yes)
        no_button = dialog.button(QMessageBox.StandardButton.No)
        yes_button.setText(CONFIG["button_yes"])
        no_button.setText(CONFIG["button_no"])
        dialog.setDefaultButton(no_button)
        if dialog.exec() != QMessageBox.StandardButton.Yes:
            return
        del self.player.queue[row]
        if not self.player.queue:
            self.player.index = -1
            self.player.clear_player()
        elif row == self.player.index:
            self.player.index = min(row, len(self.player.queue) - 1)
            self.player.load_current(autoplay=False)
        elif row < self.player.index:
            self.player.index -= 1
        self.player.save_queue()
        self.refresh()
        self.player.update_tray_menu()

    def move_item(self, delta):
        row = self.items.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < len(self.player.queue):
            return
        self.player.queue[row], self.player.queue[target] = self.player.queue[target], self.player.queue[row]
        if self.player.index == row:
            self.player.index = target
        elif self.player.index == target:
            self.player.index = row
        self.player.save_queue()
        self.refresh()
        self.items.setCurrentCell(target, 0)


class TrayPlayer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.exiting = False
        self.setWindowTitle(about.__program_name__)
        self.resize(CONFIG["window_width"], CONFIG["window_height"])
        
        ## Icon
        # Get base directory for icons
        self.icon_path = resource_path("icons", "logo.svg")
        self.setWindowIcon(QIcon(self.icon_path)) 
        
        self.queue = []
        self.index = -1
        self.playing = False
        self.reload_restore = None
        self.recovery_page = None
        self.auto_recovery_used = False
        self.recovery_in_progress = False
        self.auto_buffer_paused = False
        self.auto_buffer_pause_end = 0.0
        self.auto_buffer_pause_started = None
        self.pending_add_notifications = {}
        self.queue_window = QueueWindow(self)
        self.view = QWebEngineView()
        webengine_path = os.path.join(DIR_PATH, "webengine")
        cache_path = os.path.join(webengine_path, "cache")
        storage_path = os.path.join(webengine_path, "storage")
        os.makedirs(cache_path, exist_ok=True)
        os.makedirs(storage_path, exist_ok=True)
        self.web_profile = QWebEngineProfile(about.__program_name__, self)
        self.web_profile.setCachePath(cache_path)
        self.web_profile.setPersistentStoragePath(storage_path)
        self.view.setPage(QWebEnginePage(self.web_profile, self.view))
        self.view.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.view.loadFinished.connect(self.install_clean_player_style)
        self.refresh_shortcut = QShortcut(QKeySequence("F5"), self)
        self.refresh_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.refresh_shortcut.activated.connect(self.reload_current_video)
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.view, 1)
        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

        self.tray = QSystemTrayIcon(tray_icon(), self)
        QApplication.instance().setProperty("tray_icon", self.tray)
        
        self.menu = QMenu()
        
        # Play
        self.play_action = QAction( QIcon(resource_path("icons", "media-playback-start.svg")), 
                                    CONFIG["menubar_play_video"], 
                                    self)
        self.play_action.triggered.connect(self.toggle_play)
        self.menu.addAction(self.play_action)
        
        # Previous video
        previous = QAction( QIcon(resource_path("icons", "media-seek-backward.svg")), 
                            CONFIG["menubar_previous_video"], 
                            self)
        previous.triggered.connect(lambda: self.step(-1))
        self.menu.addAction(previous)
        
        # Next video
        next_action = QAction(  QIcon(resource_path("icons", "media-seek-forward.svg")), 
                                CONFIG["menubar_next_video"], 
                                self)
        next_action.triggered.connect(lambda: self.step(1))
        self.menu.addAction(next_action)
        
        #
        self.menu.addSeparator()
        
        # Edit queue
        manage = QAction(   QIcon(resource_path("icons", "gtk-edit.svg")), 
                            CONFIG["menubar_edit_queue"], 
                            self)
        manage.triggered.connect(self.show_queue)
        self.menu.addAction(manage)
        
        # 
        add_video = QAction(QIcon(resource_path("icons", "button_add_green.svg")), 
                            CONFIG["menubar_add_video"], 
                            self)
        add_video.triggered.connect(self.prompt_add_video)
        self.menu.addAction(add_video)
        
        # Show player
        show = QAction( QIcon(resource_path("icons", "video-x-generic.png")), 
                        CONFIG["menubar_show_player"], 
                        self)
        show.triggered.connect(self.show_player)
        self.menu.addAction(show)

        #
        self.menu.addSeparator()

        #
        self.configure_action = QAction(QIcon(resource_path("icons", "document-page-setup.png")), 
                                        CONFIG["menubar_configure"], 
                                        self)
        self.configure_action.triggered.connect(self.open_configure_editor)
        self.menu.addAction(self.configure_action)
        
        #
        self.about_action = QAction(QIcon(resource_path("icons", "status_help.png")), 
                                    CONFIG["menubar_about"], 
                                    self)
        self.about_action.triggered.connect(self.open_about)
        self.menu.addAction(self.about_action)
        
        # Coffee
        self.coffee_action = QAction(   QIcon(resource_path("icons", "emote-love.png")), 
                                        CONFIG["menubar_coffee"], 
                                        self)
        self.coffee_action.triggered.connect(self.on_coffee_action_click)
        self.menu.addAction(self.coffee_action)

        #
        self.menu.addSeparator()
        
        # Quit
        quit_action = QAction(  QIcon(resource_path("icons", "application-exit.png")), 
                                CONFIG["menubar_exit"], 
                                self)
        quit_action.triggered.connect(self.exit_application)
        self.menu.addAction(quit_action)
        
        
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()

        self.load_queue()
        if self.queue:
            self.index = 0
            self.load_current(autoplay=False)
        timer = QTimer(self)
        timer.timeout.connect(self.refresh_player_info)
        timer.start(1000)
        self.timer = timer
        self.update_tray_menu()

    def _open_file_in_text_editor(self, filepath):
        if os.name == 'nt':  # Windows
            os.startfile(filepath)
        elif os.name == 'posix':  # Linux/macOS
            subprocess.run(['xdg-open', filepath])
        
    def open_configure_editor(self):
        self._open_file_in_text_editor(CONFIG_PATH)

    def open_about(self):
        data={
            "version": about.__version__,
            "package": about.__package__,
            "program_name": about.__program_name__,
            "author": about.__author__,
            "email": about.__email__,
            "description": about.__description__,
            "url_source": about.__url_source__,
            "url_doc": about.__url_doc__,
            "url_funding": about.__url_funding__,
            "url_bugs": about.__url_bugs__
        }
        show_about_window(data,self.icon_path)

    def on_coffee_action_click(self):
        QDesktopServices.openUrl(QUrl("https://ko-fi.com/trucomanx"))

    def load_queue(self):
        try:
            with open(QUEUE_PATH, encoding="utf-8") as file:
                saved_queue = json.load(file)
            if isinstance(saved_queue, list):
                self.queue = [
                    url.strip()
                    for url in saved_queue
                    if isinstance(url, str) and video_id_from_url(url)
                ]
            else:
                self.queue = []
        except OSError:
            self.queue = []
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.queue = []

    def save_queue(self):
        try:
            os.makedirs(DIR_PATH, exist_ok=True)
            with open(QUEUE_PATH, "w", encoding="utf-8") as file:
                json.dump(self.queue, file, ensure_ascii=False, indent=2)
        except OSError as exc:
            self.tray.showMessage(CONFIG["msg_save_queue_error"], str(exc))

    def prompt_add_video(self):
        url = prompt_for_video_url(self)
        if url:
            self.add_video_url(url, self)

    def add_video_url(self, url, dialog_parent=None):
        url = url.strip()
        if not video_id_from_url(url):
            show_config_message(
                dialog_parent or self,
                QMessageBox.Icon.Warning,
                CONFIG["msg_invalid_url_title"],
                CONFIG["msg_invalid_url"],
            )
            return
        cached_title = self.queue_window.metadata.get(url, {}).get("title")
        if cached_title:
            show_notification_message(CONFIG["msg_video_added"], cached_title)
        else:
            self.pending_add_notifications[url] = self.pending_add_notifications.get(url, 0) + 1
        self.queue.append(url)
        if self.index == -1:
            self.index = 0
            self.load_current(autoplay=False)
        self.save_queue()
        self.queue_window.refresh()
        self.update_tray_menu()

    def notify_video_added(self, url, title):
        pending = self.pending_add_notifications.pop(url, 0)
        for _ in range(pending):
            show_notification_message(
                CONFIG["msg_video_added"], title or CONFIG["title_unavailable"]
            )

    def load_current(self, autoplay=True):
        if not 0 <= self.index < len(self.queue):
            self.clear_player()
            return
        self.recovery_page = None
        self.playing = autoplay
        self.auto_recovery_used = False
        self.recovery_in_progress = False
        self.auto_buffer_paused = False
        self.auto_buffer_pause_started = None
        video_id = video_id_from_url(self.queue[self.index])
        self.view.load(QUrl(f"https://www.youtube.com/watch?v={video_id}"))
        self.update_tray_menu()
        self.queue_window.refresh()

    def install_clean_player_style(self, ok):
        if not ok:
            self.recovery_in_progress = False
            return
        css = """
html,body,ytd-app { width:100% !important; height:100% !important; margin:0 !important;
padding:0 !important; overflow:hidden !important; background:#000 !important; }
ytd-masthead,#masthead-container,#secondary,#below,#comments,#related,
ytd-watch-next-secondary-results-renderer,ytd-guide-renderer,#guide,
ytd-mini-guide-renderer,#chips-wrapper,#panels,#chat-container,
ytd-merch-shelf-renderer,ytd-engagement-panel-section-list-renderer,
ytd-watch-metadata,#info,#meta,#description,#owner { display:none !important; }
ytd-watch-flexy { position:static !important; transform:none !important;
width:100vw !important; height:100vh !important; max-width:none !important; }
#columns,#primary { display:block !important; width:100vw !important;
height:100vh !important; max-width:none !important; margin:0 !important; padding:0 !important; }
#player-container-outer,#player-container-inner,#movie_player,.html5-video-container,
video.html5-main-video { position:fixed !important; inset:0 !important;
width:100vw !important; height:100vh !important; max-width:none !important;
max-height:none !important; margin:0 !important; padding:0 !important; }
video.html5-main-video { object-fit:contain !important; background:#000 !important; }
"""
        script = "(()=>{let s=document.getElementById('codex-clean-player');"
        script += "if(!s){s=document.createElement('style');s.id='codex-clean-player';document.documentElement.appendChild(s)}"
        script += "s.textContent=" + json.dumps(css) + ";"
        script += "if(!window.codexResizeHook){window.codexResizeHook=true;window.addEventListener('resize',()=>{"
        script += "const v=document.querySelector('video.html5-main-video');if(v){v.style.width=innerWidth+'px';v.style.height=innerHeight+'px';v.style.objectFit='contain';}})};})()"
        self.view.page().runJavaScript(script)
        self.recovery_in_progress = False
        if self.reload_restore is not None:
            position, was_playing = self.reload_restore
            self.reload_restore = None
            QTimer.singleShot(1500, lambda: self.restore_after_reload(position, was_playing))
        elif self.playing:
            QTimer.singleShot(1200, lambda: self.run_js("(()=>{const v=document.querySelector('video');if(v)v.play()})()"))

    def run_js(self, expression):
        self.view.page().runJavaScript(expression)

    def reload_current_video(self, automatic=False):
        if self.index < 0:
            return
        if self.recovery_in_progress:
            return
        if not automatic:
            self.auto_recovery_used = False
        self.recovery_in_progress = True
        script = "(()=>{const v=document.querySelector('video');return v?JSON.stringify({time:v.currentTime,playing:!v.paused}):''})()"
        self.view.page().runJavaScript(script, self.reload_with_position)

    def reload_with_position(self, value):
        try:
            state = json.loads(value) if value else {}
            position = max(0.0, float(state.get("time", 0)))
            was_playing = bool(state.get("playing", self.playing))
        except (TypeError, ValueError, json.JSONDecodeError):
            position, was_playing = 0.0, self.playing
        # Keep a small overlap so the failed media segment can be requested again.
        position = max(0.0, position - 5.0)
        self.reload_restore = (position, was_playing)
        if self.auto_buffer_paused:
            self.auto_buffer_pause_started = time.monotonic()
        self.playing = was_playing
        self.update_tray_menu()

        # Reload the current page in place. Replacing QWebEnginePage and clearing
        # the shared cache can strand YouTube on its skeleton/loading screen.
        self.view.reload()

    def restore_after_reload(self, position, was_playing):
        seek = json.dumps(position)
        play = "true" if was_playing else "false"
        script = "(()=>{const retry=()=>{const v=document.querySelector('video');if(!v){setTimeout(retry,500);return;}"
        script += "const restore=()=>{try{v.currentTime=" + seek + ";}catch(e){}"
        script += "if(" + play + ")v.play().catch(()=>{});else v.pause();};"
        script += "if(v.readyState>=1)restore();else v.addEventListener('loadedmetadata',restore,{once:true});};retry();})()"
        self.run_js(script)

    def toggle_play(self):
        self.auto_buffer_paused = False
        self.auto_buffer_pause_started = None
        if self.index < 0 and self.queue:
            self.index = 0
            self.load_current(autoplay=True)
            return
        if self.index >= 0:
            self.run_js("(()=>{const v=document.querySelector('video');if(v){if(v.paused)v.play();else v.pause()}})()")

    def pause_playback(self):
        if self.index < 0:
            return
        self.auto_buffer_paused = False
        self.auto_buffer_pause_started = None
        self.run_js("(()=>{const v=document.querySelector('video');if(v)v.pause()})()")
        self.playing = False
        self.update_tray_menu()

    def resume_playback(self):
        if self.index < 0:
            return
        self.auto_buffer_paused = False
        self.auto_buffer_pause_started = None
        self.run_js("(()=>{const v=document.querySelector('video');if(v)v.play().catch(()=>{})})()")
        self.playing = True
        self.update_tray_menu()

    def step(self, delta):
        if not self.queue:
            self.show_queue()
            return
        self.index = (self.index + delta) % len(self.queue)
        self.load_current(autoplay=True)

    def clear_player(self):
        self.playing = False
        self.auto_buffer_paused = False
        self.auto_buffer_pause_started = None
        self.recovery_page = None
        self.view.setHtml("<html><body style='background:#000'></body></html>")
        self.update_tray_menu()

    def refresh_player_info(self):
        if self.index < 0:
            return
        script = "(()=>{const v=document.querySelector('video');"
        script += "const now=Date.now();let ahead=0,bufferedEnd=0;"
        script += "if(v){let frontier=v.currentTime,found=false;"
        script += "for(let i=0;i<v.buffered.length;i++){const a=v.buffered.start(i),b=v.buffered.end(i);"
        script += "if(b>=frontier-0.25&&a<=frontier+0.25){frontier=Math.max(frontier,b);found=true}}"
        script += "if(found){bufferedEnd=frontier;ahead=Math.max(0,frontier-v.currentTime)}}"
        script += "let watch=window.codexBufferWatch,stalledSeconds=0,fullyBuffered=false;"
        script += "if(v){if(!watch||watch.video!==v){watch={video:v,lastBufferedEnd:bufferedEnd,lastBufferAt:now};window.codexBufferWatch=watch;}"
        script += "else if(bufferedEnd<watch.lastBufferedEnd-1){watch.lastBufferedEnd=bufferedEnd;watch.lastBufferAt=now;}"
        script += "else if(bufferedEnd>watch.lastBufferedEnd+0.25){watch.lastBufferedEnd=bufferedEnd;watch.lastBufferAt=now;}"
        script += "fullyBuffered=Number.isFinite(v.duration)&&v.duration>0&&bufferedEnd>=v.duration-1;"
        script += "stalledSeconds=!v.paused&&!v.ended&&!fullyBuffered&&ahead<=4&&v.readyState<=2?(now-watch.lastBufferAt)/1000:0;}"
        script += "const e=document.querySelector('.ytp-error-content-wrap,.ytp-error-screen');"
        script += "const t=(e&&e.innerText)||document.body.innerText||'';"
        script += "const error=/something went wrong|algo deu errado|refresh or try again later|atualize.*tente novamente/i.test(t);"
        script += "return JSON.stringify({paused:v?v.paused:true,ended:v?v.ended:false,title:document.title,error:error,"
        script += "time:v?v.currentTime:0,readyState:v?v.readyState:0,bufferAhead:ahead,"
        script += "bufferedEnd:bufferedEnd,fullyBuffered:fullyBuffered,stalledSeconds:stalledSeconds})})()"
        self.view.page().runJavaScript(script, self.got_player_status)

    def got_player_status(self, value):
        if not value:
            return
        try:
            info = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return
        previously_playing = self.playing
        self.playing = not info.get("paused", True)
        if info.get("ended") and self.queue and self.index >= 0:
            self.auto_buffer_paused = False
            self.auto_buffer_pause_started = None
            self.step(1)
            return
        buffer_ahead = float(info.get("bufferAhead", 0))
        buffered_end = float(info.get("bufferedEnd", 0))
        if self.auto_buffer_paused:
            # A manual resume/pause from the player or tray takes precedence.
            if not info.get("paused"):
                self.auto_buffer_paused = False
                self.auto_buffer_pause_started = None
            elif buffer_ahead >= 25 or (
                self.auto_buffer_pause_end > 0
                and buffered_end >= self.auto_buffer_pause_end + 10
            ):
                self.auto_buffer_paused = False
                self.auto_buffer_pause_started = None
                self.auto_recovery_used = False
                self.run_js("(()=>{const v=document.querySelector('video');if(v)v.play().catch(()=>{})})()")
                self.playing = True
                self.update_tray_menu()
                return
            else:
                self.playing = False
                self.update_tray_menu()
                if (self.auto_buffer_pause_started is not None
                        and time.monotonic() - self.auto_buffer_pause_started >= 15
                        and buffer_ahead <= 3
                        and not self.auto_recovery_used
                        and not self.recovery_in_progress):
                    self.auto_recovery_used = True
                    self.tray.showMessage(
                        CONFIG["msg_buffer_stalled_title"],
                        CONFIG["msg_buffer_stalled"],
                        QSystemTrayIcon.MessageIcon.Information,
                        4000,
                    )
                    QTimer.singleShot(300, lambda: self.reload_current_video(automatic=True))
                return
        elif (not info.get("paused") and not info.get("ended")
              and float(info.get("time", 0)) >= 10
              and not info.get("fullyBuffered")
              and buffer_ahead <= 4
              and info.get("readyState", 4) <= 2
              and info.get("stalledSeconds", 0) >= 12
              and not self.recovery_in_progress):
            # Pause before playback reaches the end of the buffered range. The
            # browser can continue fetching while the playhead stays still.
            self.auto_buffer_paused = True
            self.auto_buffer_pause_end = buffered_end
            self.auto_buffer_pause_started = time.monotonic()
            self.run_js("(()=>{const v=document.querySelector('video');if(v)v.pause()})()")
            self.playing = False
            self.tray.showMessage(
                CONFIG["msg_waiting_buffer_title"],
                CONFIG["msg_waiting_buffer"],
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )
            self.update_tray_menu()
            return
        if (info.get("error") and float(info.get("time", 0)) >= 10 and buffer_ahead <= 3
                and (info.get("stalledSeconds", 0) >= 6
                     or (info.get("paused") and previously_playing))
                and not self.auto_recovery_used
                and not self.recovery_in_progress):
            self.auto_recovery_used = True
            self.tray.showMessage(
                CONFIG["msg_video_recovery_title"],
                CONFIG["msg_video_recovery"],
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )
            QTimer.singleShot(300, lambda: self.reload_current_video(automatic=True))
            return
        self.update_tray_menu()

    def update_tray_menu(self):
        if self.playing:
            self.play_action.setText(CONFIG["menubar_pause_video"])
            self.play_action.setIcon(QIcon(resource_path("icons", "media-playback-pause.svg")))
        else:
            self.play_action.setText(CONFIG["menubar_play_video"])
            self.play_action.setIcon(QIcon(resource_path("icons", "media-playback-start.svg")))
        self.tray.setToolTip(CONFIG["tray_tooltip"])

    def show_queue(self):
        self.queue_window.refresh()
        self.queue_window.showNormal()
        self.queue_window.raise_()
        self.queue_window.activateWindow()

    def show_player(self):
        self.show()
        self.raise_()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_player()

    def exit_application(self):
        self.exiting = True
        self.tray.hide()
        self.queue_window.close()
        self.close()
        QApplication.instance().exit(0)

    def closeEvent(self, event):
        if self.exiting:
            event.accept()
        else:
            event.ignore()
            self.hide()


def main():
    
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    

    icon_path=resource_path("icons", "logo.png")
    keywords=";".join(about.__keywords__)
    
    extras=""
    
    directory_name     = about.__desktop_directory_name__
    directory_longname = about.__desktop_directory_longname__
    directory_comment  = about.__desktop_directory_comment__
    categories         = about.__desktop_categories__
    
    create_desktop_directory(   directory_name = directory_name,
                                long_name = directory_longname,
                                comment = directory_comment   )
    
    create_desktop_menu(    directory_name = directory_name,
                            basename = directory_name  )
    
    create_desktop_file(os.path.join("~",".local","share","applications"), 
                        program_name=about.__program_name__,
                        extras=extras,
                        icon_path=icon_path,
                        keywords=keywords,
                        categories=categories )
    
    for n in range(len(sys.argv)):
        if sys.argv[n] == "--autostart":
            create_desktop_directory(   directory_name = directory_name,
                                        long_name = directory_longname,
                                        comment = directory_comment,
                                        overwrite = True)
            
            create_desktop_menu(directory_name = directory_name,
                                basename = directory_name,
                                overwrite = True )
            
            create_desktop_file(os.path.join("~",".config","autostart"), 
                                overwrite=True, 
                                program_name=about.__program_name__,
                                extras=extras,
                                icon_path=icon_path,
                                keywords=keywords,
                                categories=categories )
                        
            return
        if sys.argv[n] == "--applications":
            create_desktop_directory(   directory_name = directory_name,
                                        long_name = directory_longname,
                                        comment = directory_comment,
                                        overwrite = True)
            
            create_desktop_menu(directory_name = directory_name,
                                basename = directory_name,
                                overwrite = True )
            
            create_desktop_file(os.path.join("~",".local","share","applications"), 
                                overwrite=True, 
                                program_name=about.__program_name__,
                                extras=extras,
                                icon_path=icon_path,
                                keywords=keywords,
                                categories=categories )
            
            return

    
    app = QApplication(sys.argv)
    app.setApplicationName(about.__program_name__)
    app.setQuitOnLastWindowClosed(False)
    
    if not QSystemTrayIcon.isSystemTrayAvailable():
        show_config_message(
            None,
            QMessageBox.Icon.Critical,
            CONFIG["msg_tray_unavailable_title"],
            CONFIG["msg_tray_unavailable"],
        )
        return 1
    
    player = TrayPlayer()
    player.show()
    
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

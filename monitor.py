"""Hermes Mail Monitor — local, read-only JSON dashboard (PySide6)."""
import argparse
import json
import os
import sys
import hashlib
import queue
import re
import subprocess
import tempfile
import threading
from urllib.request import Request, urlopen
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QTimer, QSize, QPoint, QUrl, QVariantAnimation, QEasingCurve, QEvent, QRectF
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPen, QPixmap, QAction, QCursor, QPainterPath, QLinearGradient, QBrush
from PySide6.QtWidgets import (QApplication, QWidget, QFrame, QLabel, QPushButton,
    QToolButton, QHBoxLayout, QVBoxLayout, QScrollArea, QSizePolicy, QMenu,
    QSystemTrayIcon, QGraphicsDropShadowEffect, QSlider, QWidgetAction, QMessageBox, QDialog, QDialogButtonBox, QSpinBox, QFormLayout)

APP_VERSION = '5.2.0'
UPDATE_REPO = 'https://github.com/ccourvoisier/Hermes-Mail-Monitor'
UPDATE_RAW = 'https://raw.githubusercontent.com/ccourvoisier/Hermes-Mail-Monitor/'
UPDATE_INTERVAL_MS = 6 * 60 * 60 * 1000


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}', value):
        raise ValueError('Version invalide')
    return tuple(map(int, value.split('.')))


def download(url, limit):
    request = Request(url, headers={'User-Agent': 'Hermes-Mail-Monitor/'+APP_VERSION,
                                   'Cache-Control': 'no-cache'})
    with urlopen(request, timeout=15) as response:
        if not response.geturl().startswith(UPDATE_RAW):
            raise ValueError('Redirection de mise à jour non autorisée')
        data = response.read(limit+1)
    if len(data) > limit:
        raise ValueError('Fichier de mise à jour trop volumineux')
    return data


def git_blob_id(data):
    return hashlib.sha1(('blob %d\0' % len(data)).encode('ascii')+data).hexdigest()


def latest_version():
    manifest = json.loads(download(UPDATE_RAW+'main/version.json', 16384))
    if not isinstance(manifest, dict):
        raise ValueError('Manifeste invalide')
    version_tuple(manifest.get('version'))
    if manifest.get('protocol') != 1:
        raise ValueError('Cette version nécessite une mise à jour manuelle depuis GitHub.')
    for key in ('commit', 'monitor_blob'):
        if not isinstance(manifest.get(key), str) or not re.fullmatch(r'[a-f0-9]{40}', manifest[key]):
            raise ValueError('Référence Git invalide')
    if not isinstance(manifest.get('notes', ''), str):
        raise ValueError('Notes de version invalides')
    return manifest


def git_command(directory, *args):
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    process = subprocess.run(['git', '-C', str(directory), *args], env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace',
        timeout=120, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if process.returncode:
        raise RuntimeError('Git : '+(process.stderr.strip() or process.stdout.strip() or 'échec'))
    return process.stdout.strip()


def atomic_bytes(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.',
                                         suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def install_update(manifest, original_bytes):
    path = Path(__file__).resolve()
    directory = path.parent
    if version_tuple(manifest['version']) <= version_tuple(APP_VERSION):
        raise ValueError('La version proposée n’est pas plus récente.')
    data = download(UPDATE_RAW+manifest['commit']+'/monitor.py', 2*1024*1024)
    if git_blob_id(data) != manifest['monitor_blob']:
        raise ValueError('Empreinte Git du fichier incorrecte ; installation annulée.')
    compile(data, str(path), 'exec')
    match = re.search(rb"(?m)^APP_VERSION = ['\"]([^'\"]+)['\"]\s*$", data)
    if not match or match.group(1).decode('ascii') != manifest['version']:
        raise ValueError('Le numéro de version téléchargé ne correspond pas au manifeste.')
    if path.read_bytes() != original_bytes:
        raise ValueError('Le fichier local a changé depuis le démarrage. Redémarrez avant de réessayer.')
    if (directory/'.git').exists():
        # Keep a real checkout consistent and never discard local tracked edits.
        if git_command(directory, 'status', '--porcelain', '--untracked-files=no'):
            raise RuntimeError('Des fichiers Git suivis ont été modifiés localement. '
                               'Enregistrez vos changements avant la mise à jour.')
        if git_command(directory, 'branch', '--show-current') != 'main':
            raise RuntimeError('Placez-vous sur la branche main avant la mise à jour.')
        origin = git_command(directory, 'remote', 'get-url', 'origin').rstrip('/')
        if origin not in (UPDATE_REPO, UPDATE_REPO+'.git',
                          'git@github.com:ccourvoisier/Hermes-Mail-Monitor.git',
                          'ssh://git@github.com/ccourvoisier/Hermes-Mail-Monitor.git'):
            raise RuntimeError('Le dépôt Git local ne correspond pas au dépôt officiel.')
        git_command(directory, 'fetch', '--no-tags', UPDATE_REPO+'.git', 'main')
        git_command(directory, 'merge-base', '--is-ancestor', manifest['commit'], 'FETCH_HEAD')
        git_command(directory, 'merge-base', '--is-ancestor', 'HEAD', manifest['commit'])
        if git_command(directory, 'status', '--porcelain', '--untracked-files=no'):
            raise RuntimeError('Le dépôt a été modifié pendant le téléchargement.')
        git_command(directory, 'merge', '--ff-only', manifest['commit'])
        # Compare Git blob rather than disk bytes, as Windows may check out CRLF.
        if git_command(directory, 'rev-parse', 'HEAD:monitor.py') != manifest['monitor_blob']:
            raise RuntimeError('La version Git installée ne correspond pas au manifeste.')
    else:
        # ZIP installation: only the application code is managed by protocol 1.
        # Preserve launchers, .venv, JSON data and local settings.
        backup = directory / ('monitor.py.'+APP_VERSION+'.bak')
        if not backup.exists():
            atomic_bytes(backup, original_bytes)
        atomic_bytes(path, data)


ROOT = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'HermesMailMonitor'
PRIORITIES = {'urgent': ('Urgent', '#fb8188'), 'action': ('À traiter', '#efbe78'), 'info': ('Info', '#8caee9')}
FIELDS = ('id', 'priority', 'sender', 'subject', 'summary', 'action', 'received_at')


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def load_source(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or not isinstance(data.get('mails'), list):
        raise ValueError('Structure JSON invalide')
    seen = set()
    for m in data['mails']:
        if (not isinstance(m, dict) or any(not isinstance(m.get(k), str) for k in FIELDS)
            or not m['id'] or m['id'] in seen or m['priority'] not in PRIORITIES):
            raise ValueError('Mail invalide ou identifiant en double')
        seen.add(m['id'])
    return data


def safe_url(value):
    if not isinstance(value, str):
        return False
    try:
        p = urlparse(value)
        return (p.scheme == 'https' and p.hostname in {'outlook.office.com', 'outlook.office365.com',
            'outlook.live.com', 'outlook.cloud.microsoft'} and p.username is None and p.password is None)
    except ValueError:
        return False


def date_value(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone()
    except (ValueError, OverflowError, TypeError):
        return None


def short_date(value):
    dt = date_value(value)
    if dt is None:
        return 'Date inconnue'
    return dt.strftime('%H:%M' if dt.date() == datetime.now().date() else '%d/%m · %H:%M')


def timestamp(value):
    dt = date_value(value)
    return dt.timestamp() if dt else 0


def make_icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor('#26384a'))
    p.drawRoundedRect(2, 2, 60, 60, 16, 16)
    p.setPen(QPen(QColor('#a9d8c6'), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawLine(18, 19, 18, 45); p.drawLine(46, 19, 46, 45); p.drawLine(18, 32, 46, 32)
    p.end()
    return QIcon(pix)


STYLE = '''
QWidget { font-family: "Segoe UI"; font-size: 12px; color: #e8edf4; }
QFrame#surface { background: #171d26; border: 1px solid #38414e; border-radius: 15px; }
QFrame#strip { background: #161c24; border: 1px solid #394451; border-radius: 11px; }
QPushButton#stripChip { border-radius: 6px; padding: 2px 6px; font-size: 11px; font-weight: 600; }
QPushButton#stripLogo { background: #26384a; color: #a9d8c6; border-radius: 5px; padding: 0; font-size: 12px; font-weight: 700; }
QPushButton#stripLogo:checked { background: #456457; color: #ffffff; }
QLabel#stripStatus { font-size: 11px; color: #a3aebd; }

QLabel#brand { font-size: 16px; font-weight: 650; color: #f0f3f8; }
QLabel#subtitle, QLabel#muted { color: #a3aebd; font-size: 11px; }
QLabel#status { color: #9daaba; font-size: 10px; }
QLabel#subject { color: #eef2f8; font-size: 13px; font-weight: 600; }
QLabel#summary { color: #c4cfdd; font-size: 12px; }
QLabel#next { color: #9fd9c2; font-size: 11px; }
QFrame#mail { background: #202834; border: 1px solid #303a47; border-radius: 12px; }
QFrame#empty { background: #1d2530; border-radius: 12px; }
QPushButton, QToolButton { background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 5px 8px; color: #b7c3d3; }
QPushButton:hover, QToolButton:hover { background: #303b4b; color: #ffffff; }
QPushButton:focus, QToolButton:focus { border-color: #7a9bc2; }
QPushButton:checked, QToolButton:checked { background: #344356; color: #eef3fb; }
QPushButton#primary { background: #304337; color: #bce7cf; }
QPushButton#primary:hover { background: #3a5544; }
QPushButton#chip { background: #222c38; border-radius: 9px; padding: 6px 8px; font-size: 11px; }
QPushButton#chip:checked { border: 1px solid #8198b5; background: #303f51; }
QScrollArea { background: transparent; border: none; }
QWidget#scrollBody { background: transparent; }
QScrollBar:vertical { width: 5px; background: transparent; margin: 3px 0; }
QScrollBar::handle:vertical { background: #526174; border-radius: 2px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QMenu { background: #202834; color: #e8edf4; border: 1px solid #435063; padding: 5px; }
QMenu::item { padding: 7px 15px; border-radius: 5px; }
QMenu::item:selected { background: #344356; }
'''


def label(text='', role=None, wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if role: w.setObjectName(role)
    w.setWordWrap(wrap)
    return w


def button(text, tip, callback, checkable=False, role=None):
    b = QPushButton(text)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setCheckable(checkable)
    if role: b.setObjectName(role)
    b.clicked.connect(callback)
    return b


class Header(QFrame):
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            handle = self.window().windowHandle()
            if not handle or not handle.startSystemMove():
                self._drag_offset = e.globalPosition().toPoint() - self.window().pos()
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        offset = getattr(self, "_drag_offset", None)
        if offset is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(e.globalPosition().toPoint() - offset)
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.window().toggle_fold()
            e.accept()


class MailCard(QFrame):
    def __init__(self, mail, expanded, toggle, dismiss):
        super().__init__()
        self.setObjectName('mail')
        layout = QVBoxLayout(self); layout.setContentsMargins(11, 9, 10, 9); layout.setSpacing(5)
        priority, color = PRIORITIES[mail['priority']]
        meta = QHBoxLayout(); meta.setSpacing(5)
        dot = label('●'); dot.setStyleSheet('color: '+color+'; font-size: 10px;')
        tag = label(priority); tag.setStyleSheet('color: '+color+'; font-size: 11px; font-weight: 600;')
        meta.addWidget(dot); meta.addWidget(tag); meta.addStretch(1)
        meta.addWidget(label(short_date(mail['received_at']), 'muted'))
        layout.addLayout(meta)
        subject = label(mail['subject'], 'subject', True); layout.addWidget(subject)
        sender = label(mail['sender'], 'muted', True); layout.addWidget(sender)
        if expanded:
            if mail['summary']: layout.addWidget(label(mail['summary'], 'summary', True))
            if mail['action']: layout.addWidget(label('→  '+mail['action'], 'next', True))
        actions = QHBoxLayout(); actions.setSpacing(3)
        actions.addWidget(button('Réduire' if expanded else 'Détails', 'Masquer ou afficher le résumé', lambda: toggle(mail['id'])))
        if safe_url(mail.get('url')):
            actions.addWidget(button('Ouvrir ↗', 'Ouvrir le mail dans Outlook', lambda: QDesktopServices.openUrl(QUrl(mail['url']))))
        actions.addStretch(1)
        actions.addWidget(button('✓', 'Marquer ce mail comme traité localement', lambda: dismiss(mail['id']), role='primary'))
        layout.addLayout(actions)


# Only an explicitly reported, timezone-aware check is authoritative.
def checked_time(data):
    value = data.get('hermes_checked_at')
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.tzinfo is None or dt.utcoffset() is None:
            return None
        return dt.astimezone()
    except (ValueError, OverflowError, TypeError):
        return None


class MicroStrip(QWidget):
    """Four fixed-width indicators, with no text in the miniature dock."""
    def __init__(self, parent):
        super().__init__(parent)
        self.colors = ['#49303a', '#493b27', '#29384f', '#efbe78']
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setAccessibleName('Hermes : urgent, action, info, contrôle')

    def set_colors(self, colors):
        self.colors = colors
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        outline = QPainterPath()
        radius = min(4.0, self.height()/2, self.width()/2)
        outline.addRoundedRect(r, radius, radius)
        p.setClipPath(outline)
        for i, value in enumerate(self.colors):
            c = QColor(value)
            gradient = QLinearGradient(0, 0, 0, self.height())
            gradient.setColorAt(0, c.lighter(115))
            gradient.setColorAt(0.55, c)
            gradient.setColorAt(1, c.darker(125))
            left = self.width()*i/4
            right = self.width()*(i+1)/4
            p.fillRect(QRectF(left, 0, right-left, self.height()), QBrush(gradient))
        p.end()


class Monitor(QWidget):
    BAR_H = 32
    PANEL_Y = 36
    WIDTH = 450
    FULL_H = 500
    MICRO_W = 300
    MICRO_H = 10
    MICRO_W_RANGE = (100, 1200)
    MICRO_H_RANGE = (4, 30)

    @staticmethod
    def bounded_dimension(value, default, limits):
        if isinstance(value, bool) or not isinstance(value, int):
            value = default
        return max(limits[0], min(limits[1], value))

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.source = Path(__file__).with_name('example.json') if args.demo else args.file
        self.state_path = ROOT / ('demo-dismissed.json' if args.demo else 'dismissed.json')
        self.config_path = ROOT / ('ui-config-v4-demo.json' if args.demo else 'ui-config-v4.json')
        old = read_json(self.state_path, [])
        self.dismissed = {x for x in old if isinstance(x, str)} if isinstance(old, list) else set()
        cfg = read_json(self.config_path, {})
        self.cfg = cfg if isinstance(cfg, dict) else {}
        self.micro_width = self.bounded_dimension(self.cfg.get('micro_width'), self.MICRO_W, self.MICRO_W_RANGE)
        self.micro_height = self.bounded_dimension(self.cfg.get('micro_height'), self.MICRO_H, self.MICRO_H_RANGE)
        self.mode = self.cfg.get('mode', 'hyper')
        if self.mode not in ('hyper', 'normal', 'panel'): self.mode = 'hyper'
        self.pinned = self.mode == 'panel'
        self.opened = self.pinned
        self.micro = self.mode == 'hyper'
        try: self.dock_fraction = max(0., min(1., float(self.cfg.get('dock_fraction', .5))))
        except (ValueError, TypeError): self.dock_fraction = .5
        self.hover_origin = None
        self.drag_origin = None
        self.dragged = False
        self.block_hover = False
        self.mail_counts = {k: 0 for k in PRIORITIES}
        self.control_color = '#efbe78' 
        self.menu_active = False
        self.hover_ticks = 0
        self.leave_ticks = 0
        self.expanded = set()
        self.filter = None
        self.last = None
        self.problem = None
        self.last_read = None
        self.tray = None
        self.update_queue = queue.Queue()
        self.update_busy = False
        self.update_candidate = None
        self.update_notified = None
        self.update_original = Path(__file__).resolve().read_bytes()
        self.setWindowTitle('Hermes Hover Bar '+APP_VERSION + (' — Démo' if args.demo else ''))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowIcon(make_icon())
        self.setStyleSheet(STYLE)
        try: opacity = float(self.cfg.get('opacity', .96))
        except (ValueError, TypeError): opacity = .96
        self.setWindowOpacity(max(.70, min(1., opacity)))

        self.mini = MicroStrip(self)
        self.mini.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mini.customContextMenuRequested.connect(lambda p: self.show_menu(self.mini.mapToGlobal(p)))
        self.strip = QFrame(self); self.strip.setObjectName('strip')
        row = QHBoxLayout(self.strip); row.setContentsMargins(8, 3, 8, 3); row.setSpacing(3)
        self.logo = button('H', 'Épingler / libérer le panneau', self.toggle_pin, True, 'stripLogo')
        self.logo.setFixedSize(23, 23); row.addWidget(self.logo)
        self.chips = {}
        for key in PRIORITIES:
            b = button('—', 'Filtrer les mails : '+PRIORITIES[key][0], lambda checked=False, k=key: self.set_filter(k), True, 'stripChip')
            b.setFixedHeight(24); self.chips[key] = b; row.addWidget(b)
        row.addStretch(1)
        self.bar_status = label('● contrôle —', 'stripStatus'); row.addWidget(self.bar_status)
        self.strip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.strip.customContextMenuRequested.connect(lambda p: self.show_menu(self.strip.mapToGlobal(p)))

        self.panel = QFrame(self); self.panel.setObjectName('surface')
        layout = QVBoxLayout(self.panel); layout.setContentsMargins(12, 10, 12, 9); layout.setSpacing(7)
        head = QHBoxLayout(); head.setSpacing(4)
        head.addWidget(label('Mails importants' + (' · DÉMO' if args.demo else ''), 'brand')); head.addStretch(1)
        self.pin_btn = button('Épingler', 'Garder le panneau ouvert', self.toggle_pin, True); head.addWidget(self.pin_btn)
        self.menu_btn = button('⋯', 'Paramètres', lambda: self.show_menu()); head.addWidget(self.menu_btn)
        layout.addLayout(head)
        self.status = label('En attente du fichier Hermes', 'status', True); layout.addWidget(self.status)
        self.filter_label = label('Tous les mails', 'muted'); layout.addWidget(self.filter_label)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget(); self.body.setObjectName('scrollBody')
        self.list_layout = QVBoxLayout(self.body); self.list_layout.setContentsMargins(0, 0, 4, 0); self.list_layout.setSpacing(7); self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.body); layout.addWidget(self.scroll, 1)
        foot = QHBoxLayout(); foot.addWidget(button('Tous', 'Afficher toutes les priorités', self.clear_filter)); foot.addStretch(1)
        foot.addWidget(button('↻', 'Relire le fichier local (ne lance pas Hermes)', lambda: self.refresh(True)))
        foot.addWidget(button('Replier', 'Fermer le panneau', self.close_panel)); layout.addLayout(foot)
        self.panel.setVisible(self.opened)
        self.logo.setChecked(self.pinned); self.pin_btn.setChecked(self.pinned)
        self.pin_btn.setText('Libérer' if self.pinned else 'Épingler')
        for w in (self.mini, self.strip, self.bar_status):
            w.installEventFilter(self)
            w.setCursor(Qt.CursorShape.SizeHorCursor)
        # Alt + drag also works over the existing logo and counters.
        for w in (self.logo, *self.chips.values()): w.installEventFilter(self)
        self.resize(self.WIDTH, self.BAR_H)
        self.anchor()
        self.animation = QVariantAnimation(self); self.animation.setDuration(190)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.animate_height)
        self.animation.finished.connect(self.finish_animation)
        self.hover_timer = QTimer(self); self.hover_timer.timeout.connect(self.poll_hover); self.hover_timer.start(70)
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(15000)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            menu = QMenu(); menu.addAction('Afficher / masquer', self.toggle_visibility); menu.addAction('Actualiser', lambda: self.refresh(True)); self.add_mode_menu(menu); menu.addAction('Dimensions du mode hyper réduit…', self.edit_micro_size); menu.addSeparator(); self.add_update_menu(menu); menu.addSeparator(); menu.addAction('Quitter', self.quit_app)
            menu.aboutToShow.connect(lambda: setattr(self, 'menu_active', True)); menu.aboutToHide.connect(lambda: setattr(self, 'menu_active', False))
            self.tray_menu = menu
            self.tray.setContextMenu(menu); self.tray.activated.connect(self.tray_activated); self.tray.show()
            self.tray.messageClicked.connect(self.offer_update)
        self.refresh(True)
        self.render()
        QApplication.instance().primaryScreenChanged.connect(lambda _: self.anchor())
        self.update_poll = QTimer(self); self.update_poll.timeout.connect(self.process_updates); self.update_poll.start(250)
        self.update_timer = QTimer(self); self.update_timer.timeout.connect(self.check_updates)
        if not args.demo and not args.no_update_check:
            self.update_timer.start(UPDATE_INTERVAL_MS)
            QTimer.singleShot(3000, self.check_updates)

    def anchor(self):
        screen = QApplication.primaryScreen()
        if not screen: return
        if hasattr(self, 'animation'): self.animation.stop()
        r = screen.availableGeometry()
        self.bar_width = min(self.WIDTH, r.width())
        self.full_height = min(self.FULL_H, max(self.BAR_H, r.height()-4))
        self.strip.setGeometry(0, 0, self.bar_width, self.BAR_H)
        self.panel.setGeometry(0, self.PANEL_Y, self.bar_width, max(1, self.full_height-self.PANEL_Y))
        mini_w = min(self.micro_width, r.width())
        mini_h = min(self.micro_height, r.height())
        width = mini_w if self.micro else self.bar_width
        height = mini_h if self.micro else (self.full_height if self.opened else self.BAR_H)
        self.mini.setGeometry(0, 0, mini_w, mini_h)
        self.mini.setVisible(self.micro)
        self.strip.setVisible(not self.micro)
        self.panel.setVisible(self.opened and not self.micro)
        self.resize(width, height)
        self.move_dock()

    def move_dock(self):
        screen = QApplication.primaryScreen()
        if not screen: return
        r = screen.availableGeometry()
        center = r.x() + round(self.dock_fraction*r.width())
        x = max(r.x(), min(r.x()+r.width()-self.width(), center-self.width()//2))
        self.move(x, r.y() if self.mode == 'hyper' else r.y()+2)

    def recenter(self):
        self.dock_fraction = .5
        self.move_dock()
        self.save_config()

    def eventFilter(self, obj, e):
        t = e.type()
        drag_area = obj in (self.mini, self.strip, self.bar_status)
        if t == QEvent.Type.UngrabMouse and self.drag_origin is not None:
            self.drag_origin = None
            if self.dragged: self.save_config()
            self.dragged = False
        if t == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
            if drag_area or e.modifiers() & Qt.KeyboardModifier.AltModifier:
                self.drag_origin = e.globalPosition().toPoint()
                self.drag_center = self.x()+self.width()/2
                self.dragged = False
                obj.grabMouse()
                return True
        if t == QEvent.Type.MouseMove and self.drag_origin is not None:
            if e.buttons() & Qt.MouseButton.LeftButton:
                dx = e.globalPosition().toPoint().x()-self.drag_origin.x()
                if abs(dx) >= 3: self.dragged = True
                if self.dragged:
                    r = QApplication.primaryScreen().availableGeometry()
                    center = self.drag_center+dx
                    self.dock_fraction = max(0., min(1., (center-r.x())/max(1,r.width())))
                    self.move_dock()
                return True
        if t == QEvent.Type.MouseButtonRelease and e.button() == Qt.MouseButton.LeftButton and self.drag_origin is not None:
            self.drag_origin = None
            obj.releaseMouse()
            if self.dragged: self.save_config()
            self.dragged = False
            self.hover_ticks = self.leave_ticks = 0
            return True
        return super().eventFilter(obj, e)

    def animate_height(self, value):
        self.resize(self.bar_width, int(value))

    def finish_animation(self):
        if not self.opened: self.panel.hide()

    def reveal_strip(self):
        if not self.micro: return
        self.micro = False
        # First hover ONLY reveals the existing strip. A second intentional
        # interaction (move within the strip, re-enter, or click) opens the panel.
        self.hover_origin = QCursor.pos()
        self.hover_ticks = self.leave_ticks = 0
        self.anchor()

    def return_micro(self):
        self.animation.stop()
        self.opened = False
        self.micro = True
        self.hover_origin = None
        self.hover_ticks = self.leave_ticks = 0
        self.anchor()

    def set_mode(self, mode):
        self.mode = mode
        self.pinned = mode == 'panel'
        self.opened = self.pinned
        self.micro = mode == 'hyper'
        self.hover_origin = None
        self.hover_ticks = self.leave_ticks = 0
        self.block_hover = True
        self.logo.setChecked(self.pinned); self.pin_btn.setChecked(self.pinned)
        self.pin_btn.setText('Libérer' if self.pinned else 'Épingler')
        self.anchor()
        if not self.isVisible(): self.show(); self.raise_()
        self.save_config()

    def set_open(self, opened):
        if opened and self.micro: self.reveal_strip()
        if self.opened == opened: return
        self.opened = opened
        self.animation.stop()
        if opened: self.panel.show()
        self.animation.setStartValue(self.height())
        self.animation.setEndValue(self.full_height if opened else self.BAR_H)
        self.animation.start()
        self.hover_ticks = self.leave_ticks = 0

    def poll_hover(self):
        if not self.isVisible() or self.menu_active or self.drag_origin is not None: return
        if QApplication.mouseButtons() & Qt.MouseButton.LeftButton: return
        pos = QCursor.pos()
        inside = self.geometry().contains(pos)
        if self.block_hover:
            if not inside: self.block_hover = False
            return
        if inside:
            self.leave_ticks = 0
            if self.micro:
                self.hover_ticks += 1
                if self.hover_ticks >= 3: self.reveal_strip()
            elif not self.opened:
                if self.hover_origin is not None:
                    if (pos-self.hover_origin).manhattanLength() < 12: return
                    self.hover_origin = None
                self.hover_ticks += 1
                if self.hover_ticks >= 3: self.set_open(True)
        else:
            self.hover_ticks = 0
            self.hover_origin = None
            if not self.pinned and not self.micro and (self.opened or self.mode == 'hyper'):
                self.leave_ticks += 1
                if self.leave_ticks >= 12:
                    if self.mode == 'hyper': self.return_micro()
                    else: self.set_open(False)

    def toggle_pin(self):
        self.pinned = not self.pinned
        if not self.pinned and self.mode == 'panel':
            self.mode = 'normal'; self.save_config()
        self.logo.setChecked(self.pinned); self.pin_btn.setChecked(self.pinned)
        self.pin_btn.setText('Libérer' if self.pinned else 'Épingler')
        if self.pinned: self.set_open(True)

    def close_panel(self):
        if self.pinned: self.toggle_pin()
        if self.mode == 'hyper': self.return_micro()
        else: self.set_open(False)
        self.block_hover = True

    def set_filter(self, key):
        self.filter = None if self.filter == key else key
        self.set_open(True); self.render()

    def clear_filter(self):
        self.filter = None; self.render()

    def toggle_details(self, mid):
        if mid in self.expanded: self.expanded.remove(mid)
        else: self.expanded.add(mid)
        self.render(keep_scroll=True)

    def dismiss(self, mid):
        self.dismissed.add(mid)
        try: write_json(self.state_path, sorted(self.dismissed))
        except OSError:
            self.dismissed.discard(mid); self.status.setText('Échec de l’enregistrement local'); return
        self.render(keep_scroll=True)

    def restore(self):
        try: write_json(self.state_path, [])
        except OSError:
            self.status.setText('Échec de la réinitialisation'); return
        self.dismissed.clear(); self.render()

    def refresh(self, force=False):
        try: data = load_source(self.source)
        except (OSError, ValueError) as e:
            self.problem = str(e); self.render_status(); return
        was_error = self.problem is not None
        self.problem = None
        self.last_read = datetime.now().astimezone()
        if force or data != self.last or was_error:
            self.last = data; self.render(keep_scroll=True)
        else: self.render_status()

    def render_status(self):
        dt = checked_time(self.last or {})
        stamp = short_date(dt.isoformat()) if dt else '—'
        self.bar_status.setText('● contrôle '+stamp)
        color = '#9fd9c2' if dt else '#efbe78'
        notes = []
        if dt:
            notes.append('Contrôle Hermes : '+dt.strftime('%d/%m/%Y à %H:%M:%S'))
            # Staleness is optional, because only the user knows the cron cadence.
            if self.args.stale_minutes > 0 and (datetime.now().astimezone()-dt).total_seconds() > self.args.stale_minutes*60:
                color = '#efbe78'; notes.append('Contrôle ancien')
            if (dt-datetime.now().astimezone()).total_seconds() > 120:
                color = '#efbe78'; notes.append('Horodatage dans le futur : vérifier Hermes')
        else:
            notes.append('Heure du contrôle non confirmée : hermes_checked_at absent ou invalide.')
            legacy = (self.last or {}).get('updated_at')
            if isinstance(legacy, str): notes.append('Dernier résultat JSON : '+short_date(legacy)+' (non confirmé)')
        if self.problem:
            color = '#fb8188'; notes.append('Source indisponible · données précédentes conservées si disponibles.')
        if self.last_read: notes.append('Lecture locale : '+self.last_read.strftime('%H:%M:%S'))
        if self.args.demo: notes.insert(0, 'DÉMONSTRATION · données fictives')
        self.control_color = color
        self.update_micro()
        self.bar_status.setStyleSheet('color: '+color+'; font-size: 11px;')
        self.bar_status.setToolTip('\n'.join(notes))
        self.status.setText(' · '.join(notes))
        self.status.setStyleSheet('color: '+color+'; font-size: 11px;')
        self.status.setToolTip(str(self.source)+ ('\n'+self.problem if self.problem else ''))

    def update_micro(self):
        vivid = {'urgent':'#ef535f','action':'#f5a623','info':'#3489ed'}
        quiet = {'urgent':'#49303a','action':'#493b27','info':'#29384f'}
        colors = [vivid[k] if self.mail_counts[k] else quiet[k] for k in PRIORITIES]
        colors.append({'#9fd9c2':'#44c969','#efbe78':'#f5a623','#fb8188':'#ef535f'}.get(self.control_color, '#f5a623'))
        self.mini.set_colors(colors)
        self.mini.setToolTip(' · '.join(f'{self.mail_counts[k] if self.last is not None else "—"} {k}' for k in PRIORITIES) + '\n' + self.bar_status.text())

    def render(self, keep_scroll=False):
        mails = [m for m in (self.last or {}).get('mails', []) if m['id'] not in self.dismissed]
        mails.sort(key=lambda m: (list(PRIORITIES).index(m['priority']), -timestamp(m['received_at'])))
        for key, name in [('urgent','urgent'), ('action','action'), ('info','info')]:
            n = sum(m['priority'] == key for m in mails)
            self.mail_counts[key] = n
            b = self.chips[key]; b.setText(f'{n if self.last is not None else "—"} {name}'); b.setChecked(self.filter == key)
            b.setStyleSheet('color: '+(PRIORITIES[key][1] if n else '#99a5b4')+';')
        self.filter_label.setText('Tous les mails' if self.filter is None else PRIORITIES[self.filter][0])
        previous = self.scroll.verticalScrollBar().value() if keep_scroll else 0
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget(): item.widget().hide(); item.widget().deleteLater()
        visible = [m for m in mails if self.filter is None or m['priority'] == self.filter]
        if not visible:
            empty = QFrame(); empty.setObjectName('empty'); v = QVBoxLayout(empty); v.setContentsMargins(14,18,14,18)
            v.addWidget(label('Aucun mail à afficher' if self.last is not None else 'En attente des données', 'subject', True))
            self.list_layout.addWidget(empty)
        for m in visible:
            self.list_layout.addWidget(MailCard(m, m['id'] in self.expanded, self.toggle_details, self.dismiss))
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(previous))
        self.render_status()
        if self.tray: self.tray.setToolTip(f'Hermes v{APP_VERSION} · {len(mails)} mail(s)')

    def add_update_menu(self, menu):
        version_label = menu.addAction('Hermes Mail Monitor v'+APP_VERSION)
        version_label.setEnabled(False)
        check = menu.addAction('Rechercher une mise à jour', lambda: self.check_updates(True))
        install = menu.addAction('Installer la mise à jour…', self.offer_update)
        def sync():
            check.setEnabled(not self.update_busy)
            install.setEnabled(not self.update_busy and self.update_candidate is not None)
            install.setText('Installer v'+self.update_candidate['version']+'…'
                            if self.update_candidate else 'Aucune mise à jour détectée')
        sync()
        menu.aboutToShow.connect(sync)

    def update_worker(self, operation, manual=False, candidate=None):
        try:
            if operation == 'check':
                result = latest_version()
            else:
                install_update(candidate, self.update_original)
                result = candidate
            self.update_queue.put((operation, manual, result, None))
        except Exception as exc:
            self.update_queue.put((operation, manual, None, str(exc)))

    def check_updates(self, manual=False):
        if self.update_busy:
            return
        self.update_busy = True
        threading.Thread(target=self.update_worker, args=('check', manual), daemon=True).start()

    def update_message(self, title, message, warning=False):
        previous = self.menu_active
        self.menu_active = True
        try:
            if warning: QMessageBox.warning(self, title, message)
            else: QMessageBox.information(self, title, message)
        finally:
            self.menu_active = previous

    def offer_update(self):
        if self.update_busy or self.update_candidate is None:
            return
        candidate = self.update_candidate.copy()
        previous = self.menu_active
        self.menu_active = True
        try:
            dialog = QMessageBox(self)
            dialog.setWindowTitle('Mise à jour Hermes Mail Monitor')
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setText('Version installée : '+APP_VERSION+'\nNouvelle version : '+candidate['version'])
            dialog.setInformativeText(candidate.get('notes', '')[:2000]+
                '\n\nInstaller et redémarrer le widget ? Vos mails, paramètres et environnement Python seront conservés.')
            dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            dialog.setDefaultButton(QMessageBox.StandardButton.No)
            dialog.button(QMessageBox.StandardButton.Yes).setText('Installer')
            dialog.button(QMessageBox.StandardButton.No).setText('Plus tard')
            accepted = dialog.exec() == QMessageBox.StandardButton.Yes
        finally:
            self.menu_active = previous
        if accepted:
            self.installing_update = True
            self.update_busy = True
            if self.tray: self.tray.showMessage('Hermes Mail Monitor', 'Téléchargement de la mise à jour…')
            # Do not terminate an accepted update while files are being replaced.
            threading.Thread(target=self.update_worker, args=('install', True, candidate)).start()

    def process_updates(self):
        try:
            operation, manual, result, error = self.update_queue.get_nowait()
        except queue.Empty:
            return
        self.update_busy = False
        self.installing_update = False
        if error:
            if manual:
                self.update_message('Mise à jour impossible', error, True)
            return
        if operation == 'check':
            if version_tuple(result['version']) > version_tuple(APP_VERSION):
                self.update_candidate = result
                if manual or not self.tray:
                    self.offer_update()
                elif self.update_notified != result['version']:
                    self.update_notified = result['version']
                    self.tray.showMessage('Hermes Mail Monitor',
                        'Version '+result['version']+' disponible. Cliquez pour installer.',
                        QSystemTrayIcon.MessageIcon.Information, 10000)
            else:
                self.update_candidate = None
                if manual: self.update_message('Hermes Mail Monitor', 'La version '+APP_VERSION+' est à jour.')
        else:
            self.update_candidate = None
            self.save_config()
            try:
                subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]],
                                 cwd=str(Path.cwd()), close_fds=True)
            except OSError as exc:
                self.update_message('Mise à jour installée',
                    'Redémarrage automatique impossible. Quittez puis relancez le widget.\n'+str(exc), True)
                return
            self.quit_app()

    def add_mode_menu(self, menu):
        modes = menu.addMenu('Mode d’affichage')
        for key, title in [('hyper', 'Hyper réduit'), ('normal', 'Bandeau texte (V4)'), ('panel', 'Panneau permanent')]:
            action = modes.addAction(title)
            action.setCheckable(True); action.setChecked(self.mode == key)
            action.triggered.connect(lambda checked=False, k=key: self.set_mode(k))
            modes.aboutToShow.connect(lambda a=action, k=key: a.setChecked(self.mode == k))
            if key == 'hyper':
                def sync_size(a=action):
                    a.setText(f'Hyper réduit ({self.micro_width} × {self.micro_height})')
                sync_size()
                modes.aboutToShow.connect(sync_size)

    def show_menu(self, pos=None):
        self.menu_active = True
        menu = QMenu(self)
        menu.addAction('Tout réafficher', self.restore)
        menu.addAction('Actualiser le fichier', lambda: self.refresh(True))
        self.add_mode_menu(menu)
        menu.addAction('Recentrer', self.recenter)
        menu.addAction('Dimensions du mode hyper réduit…', self.edit_micro_size)
        container = QWidget(); l = QHBoxLayout(container); l.setContentsMargins(12,4,12,4)
        l.addWidget(label('Opacité', 'muted')); slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(70,100); slider.setValue(round(self.windowOpacity()*100)); slider.setMinimumWidth(100)
        slider.valueChanged.connect(lambda value: self.setWindowOpacity(value/100)); l.addWidget(slider)
        action = QWidgetAction(menu); action.setDefaultWidget(container); menu.addAction(action)
        menu.addSeparator(); self.add_update_menu(menu); menu.addSeparator(); menu.addAction('Masquer', self.hide_to_tray); menu.addAction('Quitter', self.quit_app)
        try: menu.exec(pos if isinstance(pos, QPoint) else self.menu_btn.mapToGlobal(QPoint(0,self.menu_btn.height())))
        finally: self.menu_active = False; self.save_config()

    def edit_micro_size(self):
        previous = self.menu_active
        self.menu_active = True
        try:
            dialog = QDialog(self)
            dialog.setWindowTitle('Dimensions du mode hyper réduit')
            dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            dialog.setStyleSheet(STYLE + """
                QDialog { background: #171d26; }
                QSpinBox { background: #202834; border: 1px solid #435063;
                           border-radius: 6px; padding: 5px; }
                """)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(16, 16, 16, 16)
            layout.setSpacing(12)
            layout.addWidget(label('Dimensions du bandeau', 'brand'))
            layout.addWidget(label('Seul le mode hyper réduit est modifié.', 'muted', True))
            form = QFormLayout()
            width = QSpinBox(dialog)
            width.setRange(*self.MICRO_W_RANGE)
            width.setSuffix(' px')
            width.setValue(self.micro_width)
            height = QSpinBox(dialog)
            height.setRange(*self.MICRO_H_RANGE)
            height.setSuffix(' px')
            height.setValue(self.micro_height)
            form.addRow('Largeur', width)
            form.addRow('Hauteur', height)
            layout.addLayout(form)

            preview_label = label('Aperçu (largeur à 1/3, hauteur réelle)', 'muted')
            layout.addWidget(preview_label)
            preview = MicroStrip(dialog)
            preview.setCursor(Qt.CursorShape.ArrowCursor)
            preview.set_colors(list(self.mini.colors))
            preview_area = QFrame(dialog)
            preview_area.setObjectName('empty')
            preview_area.setMinimumSize(420, 58)
            preview_layout = QVBoxLayout(preview_area)
            preview_layout.setContentsMargins(8, 8, 8, 8)
            preview_layout.addWidget(preview, 0, Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(preview_area)
            def refresh_preview():
                preview.setFixedSize(max(1, round(width.value()/3)), height.value())
                preview.setToolTip(f'{width.value()} × {height.value()} px')
            width.valueChanged.connect(refresh_preview)
            height.valueChanged.connect(refresh_preview)
            refresh_preview()
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                       QDialogButtonBox.StandardButton.Cancel |
                                       QDialogButtonBox.StandardButton.RestoreDefaults)
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Appliquer')
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Annuler')
            reset = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
            reset.setText('Par défaut')
            def reset_dimensions():
                width.setValue(self.MICRO_W)
                height.setValue(self.MICRO_H)
            reset.clicked.connect(reset_dimensions)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.micro_width = width.value()
                self.micro_height = height.value()
                if self.micro:
                    self.anchor()
                else:
                    # Do not resize or interrupt either existing non-miniature mode.
                    self.mini.resize(self.micro_width, self.micro_height)
                self.save_config()
        finally:
            self.menu_active = previous

    def save_config(self):
        try: write_json(self.config_path, {'opacity': self.windowOpacity(), 'mode': self.mode, 'dock_fraction': self.dock_fraction, 'micro_width': self.micro_width, 'micro_height': self.micro_height})
        except OSError: pass

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger: self.toggle_visibility()

    def toggle_visibility(self):
        if self.isVisible(): self.hide_to_tray()
        else: self.show(); self.anchor(); self.raise_(); self.refresh(True)

    def hide_to_tray(self):
        self.save_config()
        if self.tray: self.hide()
        else: self.quit_app()

    def closeEvent(self, event):
        if self.tray: event.ignore(); self.hide_to_tray()
        else: event.accept(); self.quit_app()

    def quit_app(self):
        if self.update_busy and getattr(self, 'installing_update', False):
            self.update_message('Hermes Mail Monitor', 'Une installation est en cours. Réessayez après sa fin.')
            return
        self.save_config()
        if self.tray: self.tray.hide()
        QApplication.instance().quit()


def main():
    parser = argparse.ArgumentParser(description='Hermes Hover Bar '+APP_VERSION)
    parser.add_argument('--version', action='version', version=APP_VERSION)
    parser.add_argument('--no-update-check', action='store_true', help='Disable automatic GitHub checks')
    parser.add_argument('--file', type=Path, default=ROOT / 'important-mails.json')
    parser.add_argument('--demo', action='store_true')
    parser.add_argument('--stale-minutes', type=int, default=0, help='Optional maximum age of last Hermes check (0 disables)')
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName('Hermes Mail Monitor')
    app.setQuitOnLastWindowClosed(False)
    monitor = Monitor(args)
    monitor.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()

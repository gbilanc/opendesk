"""
Widget that displays the local session ID and password.

Shows a TeamViewer/AnyDesk-like "Your Session ID" panel at the top
of the main window, with copy buttons and a refresh action.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QIcon, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from opendesk.crypto.auth import generate_otp
from opendesk.ui.widgets.flash_button import flash_button

logger = logging.getLogger(__name__)


def _theme_toggle_icon() -> QIcon:
    """Icona sole/luna disegnata in codice (metà chiara, metà scura).

    Niente glifi emoji: su Windows ogni carattere fuori dal font base
    scatena una font-fallback DirectWrite (``populateFamily``), che su
    macchine con font database degradato blocca l'UI thread per secondi
    o definitivamente (RCA 2026-11-21, hang in ``DWriteCreateFactory``).
    """
    pm = QPixmap(16, 16)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QBrush(QColor("#f5c518")))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawChord(1, 1, 14, 14, 90 * 16, 180 * 16)  # metà chiara
    p.setBrush(QBrush(QColor("#3b4252")))
    p.drawChord(1, 1, 14, 14, 270 * 16, 180 * 16)  # metà scura
    p.end()
    return QIcon(pm)


class SessionInfoWidget(QWidget):
    """Displays the device identity, session ID and password.

    Shows the persistent device ID (UUID), an editable device name,
    and the current session ID + password for incoming connections.
    """

    session_refreshed = Signal(str, str)  # session_id, password
    device_name_changed = Signal(str)  # new device name
    theme_toggle_requested = Signal()  # switch light/dark theme

    def __init__(
        self,
        device_id: str = "",
        device_name: str = "",
        theme_toggle: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._session_id = ""
        self._password = ""
        self._device_id = device_id
        self._device_name = device_name
        self._theme_toggle = theme_toggle
        self._name_editing = False
        self._setup_ui()
        # Don't auto-create session — MainWindow pushes it via set_session()

    # ── UI ──────────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setObjectName("SessionInfoWidget")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)

        # ── Local device panel ──
        panel = QGroupBox("Local Device", self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(2)
        outer.addWidget(panel)

        # ── Row 1: Device info ──
        row1 = QHBoxLayout()
        row1.setSpacing(6)

        device_label = QLabel("Device:")
        device_label.setObjectName("FieldLabel")
        row1.addWidget(device_label)

        self._device_name_label = QLabel(self._device_name)
        self._device_name_label.setObjectName("DeviceNameLabel")
        self._device_name_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._device_name_label.mousePressEvent = self._start_name_edit  # type: ignore[method-assign]
        row1.addWidget(self._device_name_label)

        self._device_id_label = QLabel(self._device_id[:8])
        self._device_id_label.setObjectName("MutedLabel")
        self._device_id_label.setToolTip(
            f"UUID: {self._device_id}\n"
            "Usa questo UUID per pre-autorizzare il dispositivo in Settings → Security"
        )
        row1.addWidget(self._device_id_label)

        # Name editor (hidden by default)
        self._name_editor = QLineEdit(self._device_name)
        self._name_editor.setFixedHeight(24)
        self._name_editor.setMaximumWidth(180)
        self._name_editor.setVisible(False)
        self._name_editor.returnPressed.connect(self._finish_name_edit)
        self._name_editor.editingFinished.connect(self._finish_name_edit)
        row1.addWidget(self._name_editor)

        row1.addStretch(1)
        layout.addLayout(row1)

        # ── Row 2: Session ID (large, for sharing/connecting) ──
        row2 = QHBoxLayout()
        row2.setSpacing(6)

        id_label = QLabel("Session ID:")
        id_label.setObjectName("FieldLabel")
        row2.addWidget(id_label)

        self._id_display = QLabel("—")
        self._id_display.setObjectName("SessionIdDisplay")
        row2.addWidget(self._id_display)

        self._copy_id_btn = QPushButton("Copy")
        self._copy_id_btn.setFixedHeight(26)
        self._copy_id_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_id_btn.setStyleSheet(self._button_style())
        self._copy_id_btn.clicked.connect(self._copy_device_id)
        row2.addWidget(self._copy_id_btn)

        row2.addStretch(1)

        layout.addLayout(row2)

        # ── Row 3: Password ──
        row3 = QHBoxLayout()
        row3.setSpacing(6)

        pwd_label = QLabel("Password:")
        pwd_label.setObjectName("FieldLabel")
        row3.addWidget(pwd_label)

        self._pwd_display = QLabel("—")
        self._pwd_display.setObjectName("SessionPwdDisplay")
        row3.addWidget(self._pwd_display)

        self._copy_pwd_btn = QPushButton("Copy")
        self._copy_pwd_btn.setFixedHeight(26)
        self._copy_pwd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_pwd_btn.setStyleSheet(self._button_style())
        self._copy_pwd_btn.clicked.connect(self._copy_password)
        row3.addWidget(self._copy_pwd_btn)

        row3.addStretch(1)

        # ── Refresh button (right-aligned) ──
        # Icona nativa QStyle: niente glifi emoji → niente font-fallback
        # DirectWrite (vedi nota in _theme_toggle_icon).
        self._refresh_btn = QPushButton("New Session")
        self._refresh_btn.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
        )
        self._refresh_btn.setFixedHeight(26)
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setProperty("class", "flat")
        self._refresh_btn.clicked.connect(self.refresh_session)
        row3.addWidget(self._refresh_btn)

        # ── Theme switch (next to New Session) ──
        self._theme_btn = QPushButton()
        self._theme_btn.setIcon(_theme_toggle_icon())
        self._theme_btn.setFixedHeight(26)
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setToolTip("Switch light/dark theme (Ctrl+T)")
        self._theme_btn.setProperty("class", "flat")
        self._theme_btn.clicked.connect(lambda: self.theme_toggle_requested.emit())
        self._theme_btn.setVisible(self._theme_toggle)
        row3.addWidget(self._theme_btn)

        layout.addLayout(row3)

    @Slot(str)
    def set_theme(self, theme: str) -> None:
        """Update the switch tooltip (the icon is theme-agnostic)."""
        self._theme_btn.setToolTip(
            "Switch to light theme (Ctrl+T)"
            if theme == "dark"
            else "Switch to dark theme (Ctrl+T)"
        )

    @staticmethod
    def _button_style() -> str:
        return """
            QPushButton {
                padding: 2px 10px;
                font-size: 12px;
                font-weight: 600;
            }
        """

    # ── Properties ──────────────────────────────────────────────────

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def password(self) -> str:
        return self._password

    @Slot(str, str)
    def set_session(self, session_id: str, password: str) -> None:
        """Aggiorna la sessione mostrata (chiamato da MainWindow)."""
        self._session_id = session_id
        self._password = password
        self._id_display.setText(self._format_session_id())
        self._pwd_display.setText(password)

    # ── Device name editing ────────────────────────────────────────

    @Slot()
    def set_device_name(self, name: str) -> None:
        """Update the displayed device name (from settings)."""
        self._device_name = name
        self._device_name_label.setText(name)
        self._name_editor.setText(name)

    def _start_name_edit(self, event: QMouseEvent | None = None) -> None:  # noqa: N802
        """Show the name editor in place of the label."""
        self._device_name_label.setVisible(False)
        self._name_editor.setText(self._device_name)
        self._name_editor.setVisible(True)
        self._name_editor.selectAll()
        self._name_editor.setFocus()

    @Slot()
    def _finish_name_edit(self) -> None:  # noqa: N802
        """Apply the new name and emit signal."""
        new_name = self._name_editor.text().strip()
        if not new_name:
            new_name = self._device_name
        self._device_name = new_name
        self._device_name_label.setText(new_name)
        self._device_name_label.setVisible(True)
        self._name_editor.setVisible(False)
        self.device_name_changed.emit(new_name)

    # ── Session lifecycle ───────────────────────────────────────────

    def _format_device_id(self) -> str:
        """Format device UUID as a short readable ID."""
        # Show first 8 chars, uppercase, with dash
        raw = self._device_id.replace("-", "")[:8].upper()
        return f"{raw[:4]}-{raw[4:]}" if len(raw) > 4 else raw

    def _format_session_id(self) -> str:
        """Format the numeric session id for display (kept grouped)."""
        return self._session_id or "—"

    @Slot()
    def refresh_session(self) -> None:
        """Genera una nuova password e chiede a MainWindow di creare la sessione.

        NON crea qui il ``PendingSession``: MainWindow lo crea una sola
        volta via ``ConnectionService``.  Prima questa funzione calcolava
        l'hash Argon2 e MainWindow lo ricalcolava subito dopo — due hash
        sul main thread e una sessione orfana in ``_pending_sessions``.
        """
        password = generate_otp()
        self._password = password

        # Show the numeric session id as the connect identifier
        self._id_display.setText(self._format_session_id())
        self._pwd_display.setText(password)

        logger.info(
            "New session password generated (device: %s)", self._format_device_id()
        )
        self.session_refreshed.emit("", password)

    @Slot()
    def _copy_device_id(self) -> None:
        """Copy the numeric session id (digits only) to the clipboard."""
        clipboard = QApplication.clipboard()
        clipboard.setText(self._session_id.replace(" ", ""))
        flash_button(self._copy_id_btn, "Copied!")
        logger.info("Session ID copied: %s", self._session_id)

    @Slot()
    def _copy_password(self) -> None:
        """Copy password to the clipboard."""
        clipboard = QApplication.clipboard()
        clipboard.setText(self._password)
        flash_button(self._copy_pwd_btn, "Copied!")
        logger.info("Password copied")

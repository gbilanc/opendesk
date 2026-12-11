"""
Connection manager UI.

Provides:
- ConnectionPanel — widget embedded in MainWindow's central area
- SessionStatusWidget — status display for the status bar

The device list has been removed: connection to saved devices happens
via the Address Book window (AddressBookDialog).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════
# Connection panel
# ═══════════════════════════════════════════════════════════════════


class ConnectionPanel(QWidget):
    """Embedded panel for connecting to remote devices.

    Offers manual entry (device ID + password) and opens the Address
    Book window for saved devices.

    Emits ``connection_requested(session_id, password)`` when the user
    initiates a connection.
    """

    connection_requested = Signal(str, str)  # session_id, password
    file_transfer_requested = Signal(str, str)  # device_id, password (programmatic API)
    disconnect_requested = Signal()  # disconnect current session
    address_book_requested = Signal()  # open the address book window
    quit_requested = Signal()  # close the application

    def __init__(
        self,
        device_registry=None,
        local_device_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._registry = device_registry
        self._local_device_id = local_device_id
        self._setup_ui()

    # ── UI setup ────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)

        # ── Manual connection panel ──
        self._manual_form = QGroupBox("Manual Connection", self)
        manual_layout = QVBoxLayout(self._manual_form)
        manual_layout.setContentsMargins(10, 6, 10, 6)
        manual_layout.setSpacing(6)

        # Device ID e Password sovrapposti in verticale
        self._manual_id = QLineEdit()
        self._manual_id.setPlaceholderText("Session ID (numeric) or full Device UUID")
        self._manual_id.setObjectName("ManualIdInput")
        self._manual_id.setMinimumHeight(36)
        manual_layout.addWidget(self._manual_id)

        self._manual_pwd = QLineEdit()
        self._manual_pwd.setPlaceholderText("Password")
        self._manual_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self._manual_pwd.setMinimumHeight(36)
        self._manual_pwd.returnPressed.connect(self._on_manual_connect)
        manual_layout.addWidget(self._manual_pwd)

        self._manual_connect_btn = QPushButton("Connect")
        self._manual_connect_btn.setProperty("class", "primary")
        self._manual_connect_btn.setFixedHeight(26)
        self._manual_connect_btn.setFixedWidth(100)
        self._manual_connect_btn.setEnabled(False)
        self._manual_connect_btn.clicked.connect(self._on_manual_connect)
        manual_layout.addWidget(self._manual_connect_btn)

        self._manual_id.textChanged.connect(self._on_manual_input_changed)
        self._manual_pwd.textChanged.connect(self._on_manual_input_changed)

        layout.addWidget(self._manual_form)

        # ── Action buttons row (sotto il pannello) ──
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self._address_book_btn = QPushButton("📖 Address Book...")
        self._address_book_btn.setProperty("class", "primary")
        self._address_book_btn.clicked.connect(self.address_book_requested.emit)
        btn_row.addWidget(self._address_book_btn)

        btn_row.addStretch()

        self._disconnect_btn = QPushButton("Disconnect")
        self._disconnect_btn.setEnabled(False)
        self._disconnect_btn.setProperty("class", "danger")
        self._disconnect_btn.clicked.connect(self._on_disconnect)
        btn_row.addWidget(self._disconnect_btn)

        self._quit_btn = QPushButton("✕ Fine lavoro")
        self._quit_btn.setToolTip("Chiudi OpenDesk")
        self._quit_btn.setProperty("class", "danger")
        self._quit_btn.setFixedWidth(160)
        self._quit_btn.clicked.connect(self.quit_requested.emit)
        btn_row.addWidget(self._quit_btn)

        layout.addLayout(btn_row)

    # ── public API ──────────────────────────────────────────────────

    def set_connected(self, connected: bool) -> None:
        """Enable/disable Disconnect based on connection state."""
        self._disconnect_btn.setEnabled(connected)

    # ── slots ───────────────────────────────────────────────────────

    def _on_manual_input_changed(self) -> None:
        has_id = bool(self._manual_id.text().strip())
        has_pwd = bool(self._manual_pwd.text().strip())
        self._manual_connect_btn.setEnabled(has_id and has_pwd)

    def _on_manual_connect(self) -> None:
        device_id = self._manual_id.text().strip()
        password = self._manual_pwd.text().strip()
        logger.info("Manual connect clicked: id=%s, pwd_filled=%s", device_id[:8], bool(password))
        if not device_id or not password:
            logger.warning("Manual connect aborted: empty device ID or password")
            return
        self.connection_requested.emit(device_id, password)

    @Slot()
    def _on_disconnect(self) -> None:
        """Emit disconnect_requested signal."""
        self.disconnect_requested.emit()

    def _connect_device(self, device_id: str, session_id: str, trusted: bool) -> None:
        """Connect to a device, prompting for a password when needed."""
        if not session_id:
            QMessageBox.warning(
                self,
                "Device offline",
                "This device is not currently connected to the relay.\nPlease try again later.",
            )
            return
        if not trusted:
            QMessageBox.warning(
                self,
                "Not trusted",
                "This device is not pre-authorized. Please connect manually "
                "with a password, or pre-authorize it in the Address Book.",
            )
            return
        self.connection_requested.emit(device_id, "")


# ═══════════════════════════════════════════════════════════════════
# Session status widget
# ═══════════════════════════════════════════════════════════════════


class SessionStatusWidget(QWidget):
    """Shows the status of the current session in the status bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        self._indicator = QLabel("●")
        self._indicator.setObjectName("StatusDot")
        self._indicator.setProperty("class", "off")
        layout.addWidget(self._indicator)

        self._label = QLabel("Disconnected")
        self._label.setProperty("class", "off")
        layout.addWidget(self._label)

    @Slot(str)
    def set_status(self, status: str, connected: bool = False) -> None:
        """Update the displayed status."""
        self._label.setText(status)
        state = "on" if connected else "off"
        for widget in (self._indicator, self._label):
            widget.setProperty("class", state)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

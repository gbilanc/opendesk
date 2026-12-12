"""
Address book window (rubrica).

Manages the list of saved devices persisted in the DeviceRegistry
(entries with ``saved=True``).  Online devices are highlighted;
offline devices are shown in grey.

Signals:
- connection_requested(device_id) — user wants to connect to a device.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opendesk.core.device_registry import DeviceEntry, DeviceRegistry

logger = logging.getLogger(__name__)


class AddressBookDialog(QDialog):
    """Rubrica dei dispositivi salvati, con evidenzia dispositivi online."""

    connection_requested = Signal(str, str)  # device_id, password

    def __init__(
        self,
        device_registry: DeviceRegistry | None = None,
        local_device_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Address Book")
        self.setMinimumSize(520, 480)
        self._registry = device_registry
        self._local_device_id = local_device_id
        self._setup_ui()
        self.refresh()

    # ── UI setup ────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        title = QLabel("Saved devices")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        # ── Search box ──
        self._search = QLineEdit()
        self._search.setPlaceholderText("🔍 Search by name or ID...")
        self._search.setMinimumHeight(34)
        self._search.textChanged.connect(self.refresh)
        layout.addWidget(self._search)

        # ── Device list ──
        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(self._on_double_clicked)
        self._list.currentItemChanged.connect(lambda *_: self._refresh_buttons())

        QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self._list).activated.connect(
            self._on_remove
        )
        QShortcut(QKeySequence("F2"), self._list).activated.connect(self._on_rename)
        layout.addWidget(self._list, 1)

        # ── Password (per device non pre-autorizzati) ──
        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(6)
        self._pwd_edit = QLineEdit()
        self._pwd_edit.setPlaceholderText("Password (obbligatoria se il trust non è reciproco)")
        self._pwd_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._pwd_edit.setMinimumHeight(30)
        self._pwd_edit.returnPressed.connect(self._on_connect)
        pwd_row.addWidget(self._pwd_edit, 1)
        layout.addLayout(pwd_row)

        self._empty_label = QLabel("No devices in the address book.\nUse ➕ Add to save one.")
        self._empty_label.setObjectName("EmptyStateDescription")
        self._empty_label.setWordWrap(True)
        layout.addWidget(self._empty_label)

        # ── Buttons row 1 (management) ──
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        btn_add = QPushButton("➕ Add")
        btn_add.clicked.connect(self._on_add)
        row1.addWidget(btn_add)

        self._btn_rename = QPushButton("✏ Rename")
        self._btn_rename.clicked.connect(self._on_rename)
        row1.addWidget(self._btn_rename)

        self._btn_remove = QPushButton("🗑 Remove")
        self._btn_remove.clicked.connect(self._on_remove)
        row1.addWidget(self._btn_remove)

        row1.addStretch()
        layout.addLayout(row1)

        # ── Buttons row 2 (trust + connect) ──
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        self._btn_trust = QPushButton("✅ Pre-authorize")
        self._btn_trust.clicked.connect(self._on_toggle_trust)
        row2.addWidget(self._btn_trust)

        self._btn_forget = QPushButton("🧹 Forget secrets")
        self._btn_forget.clicked.connect(self._on_forget_secrets)
        row2.addWidget(self._btn_forget)

        self._btn_copy = QPushButton("📋 Copy UUID")
        self._btn_copy.clicked.connect(self._on_copy_uuid)
        row2.addWidget(self._btn_copy)

        row2.addStretch()

        btn_connect = QPushButton("Connect")
        btn_connect.setProperty("class", "primary")
        btn_connect.clicked.connect(self._on_connect)
        row2.addWidget(btn_connect)

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        row2.addWidget(btn_close)

        layout.addLayout(row2)

    # ── helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _device_id(item: QListWidgetItem) -> str:
        return item.data(0x0100) or ""  # Qt.ItemDataRole.UserRole

    def _selected_entry(self) -> DeviceEntry | None:
        item = self._list.currentItem()
        if item is None or not self._registry:
            return None
        return self._registry.get(self._device_id(item))

    def _refresh_buttons(self) -> None:
        """Enable/disable item actions based on the current selection."""
        has_selection = self._list.currentItem() is not None
        for widget in (
            self._btn_rename,
            self._btn_remove,
            self._btn_trust,
            self._btn_forget,
            self._btn_copy,
        ):
            widget.setEnabled(has_selection)
        self._refresh_trust_button()

    def _refresh_trust_button(self) -> None:
        entry = self._selected_entry()
        if entry is not None and hasattr(self, "_btn_trust"):
            self._btn_trust.setText(
                "❌ Revoke pre-authorization" if entry.trusted else "✅ Pre-authorize"
            )

    # ── public API ──────────────────────────────────────────────────

    def refresh(self) -> None:
        """Rebuild the device list from the registry (online highlighted)."""
        self._list.clear()
        query = self._search.text().strip()
        if self._registry is None:
            devices: list[DeviceEntry] = []
        else:
            saved = self._registry.saved()
            devices = self._registry.find(query) if query else saved
            devices = [
                d
                for d in devices
                if d.saved and d.device_id != self._local_device_id
            ]

        for dev in devices:
            marker = "🟢 " if dev.online else "⚪ "
            trust = "  ✅" if dev.trusted else ""
            name = dev.device_name or dev.device_id[:8]
            item = QListWidgetItem(f"{marker}{name}  ({dev.device_id[:8]}…){trust}")
            item.setData(0x0100, dev.device_id)
            tip = f"ID: {dev.device_id}"
            if dev.online:
                tip += "\n● Online"
                if dev.session_id:
                    tip += f" — session: {dev.session_id}"
            else:
                tip += "\n○ Offline"
            if dev.trusted:
                tip += "\nPre-authorized — password-less connection"
            item.setToolTip(tip)
            # Grey out offline devices
            if not dev.online:
                from PySide6.QtGui import QColor

                item.setForeground(QColor("gray"))
            self._list.addItem(item)

        has_items = bool(devices)
        self._list.setVisible(has_items)
        self._empty_label.setVisible(not has_items)
        self._refresh_buttons()

    # ── slots ───────────────────────────────────────────────────────

    def _on_add(self) -> None:
        """Add a device to the address book (ID + optional name)."""
        if not self._registry:
            return
        device_id, ok = QInputDialog.getText(self, "Add device", "Device ID (UUID):")
        device_id = device_id.strip()
        if not ok or not device_id:
            return
        name, ok = QInputDialog.getText(self, "Add device", "Device name (optional):")
        if not ok:
            name = ""
        self._registry.upsert(device_id, device_name=name.strip() or device_id[:8])
        self._registry.set_saved(device_id)
        self.refresh()

    def _on_rename(self) -> None:
        entry = self._selected_entry()
        if entry is None or not self._registry:
            return
        name, ok = QInputDialog.getText(
            self, "Rename device", "Device name:", text=entry.device_name
        )
        if ok and name.strip():
            self._registry.upsert(entry.device_id, device_name=name.strip())
            self.refresh()

    def _on_remove(self) -> None:
        entry = self._selected_entry()
        if entry is None or not self._registry:
            return
        confirm = QMessageBox.question(
            self,
            "Remove device",
            f'Remove "{entry.device_name or entry.device_id[:8]}" from the address book?',
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        # Only unsave: the entry (trust, secrets) is kept for password-less
        # reconnection and merge_from_relay won't re-add it to the book.
        self._registry.set_saved(entry.device_id, saved=False)
        self.refresh()

    def _on_toggle_trust(self) -> None:
        entry = self._selected_entry()
        if entry is None or not self._registry:
            return
        self._registry.set_trusted(entry.device_id, not entry.trusted)
        self.refresh()

    def _on_forget_secrets(self) -> None:
        entry = self._selected_entry()
        if entry is None or not self._registry:
            return
        self._registry.forget_secrets(entry.device_id)
        self.refresh()

    def _on_copy_uuid(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(entry.device_id)

    def _on_connect(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            logger.warning("Address book connect clicked with no selection")
            return
        logger.info("Address book connect clicked: %s", entry.device_id[:8])
        self.connection_requested.emit(entry.device_id, self._pwd_edit.text().strip())

    def _on_double_clicked(self, item: QListWidgetItem) -> None:
        self.connection_requested.emit(self._device_id(item), self._pwd_edit.text().strip())

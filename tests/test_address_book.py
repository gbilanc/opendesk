"""Test per AddressBookDialog e ConnectionPanel senza lista dispositivi."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from opendesk.core.device_registry import DeviceRegistry


@pytest.fixture()
def registry(tmp_path) -> DeviceRegistry:
    """Registry persistente temporaneo."""
    return DeviceRegistry(path=tmp_path / "registry.json")


@pytest.fixture()
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class TestRegistrySaved:
    """Campo saved (rubrica) nel registry."""

    def test_saved_empty_by_default(self, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        assert registry.saved() == []

    def test_set_saved_and_list(self, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        entries = registry.saved()
        assert len(entries) == 1
        assert entries[0].device_id == "dev-1"
        assert entries[0].saved is True

    def test_unset_saved(self, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        registry.set_saved("dev-1", saved=False)
        assert registry.saved() == []

    def test_saved_persists(self, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        # Ricarica da disco
        reloaded = DeviceRegistry(path=registry._path)
        assert [d.device_id for d in reloaded.saved()] == ["dev-1"]

    def test_saved_sorted_by_name(self, registry: DeviceRegistry) -> None:
        registry.upsert("b", device_name="Bravo")
        registry.upsert("a", device_name="Alpha")
        registry.set_saved("b")
        registry.set_saved("a")
        assert [d.device_name for d in registry.saved()] == ["Alpha", "Bravo"]


class TestConnectionPanel:
    """Il pannello non ha più la lista dispositivi."""

    def test_no_device_list(self, qapp) -> None:
        from opendesk.ui.connections import ConnectionPanel

        panel = ConnectionPanel(device_registry=registry, local_device_id="local")
        # Nessuna lista: non esiste update_device_list né vista dispositivi
        assert not hasattr(panel, "update_device_list")
        assert not hasattr(panel, "_list_view")
        assert not hasattr(panel, "_model")

    def test_address_book_signal(self, qapp) -> None:
        from opendesk.ui.connections import ConnectionPanel

        panel = ConnectionPanel(device_registry=registry, local_device_id="local")
        received = []
        panel.address_book_requested.connect(lambda: received.append(True))
        panel._address_book_btn.click()
        assert received == [True]

    def test_manual_connect_emits(self, qapp) -> None:
        from opendesk.ui.connections import ConnectionPanel

        panel = ConnectionPanel(device_registry=registry, local_device_id="local")
        received = []
        panel.connection_requested.connect(lambda d, p: received.append((d, p)))
        panel._manual_id.setText("ABC-12345")
        panel._manual_pwd.setText("secret")
        panel._manual_connect_btn.click()
        assert received == [("ABC-12345", "secret")]


class TestAddressBookDialog:
    """Finestra rubrica."""

    def _dialog(self, qapp, registry: DeviceRegistry):
        from opendesk.ui.address_book_dialog import AddressBookDialog

        return AddressBookDialog(device_registry=registry)

    def test_empty_state(self, qapp, registry: DeviceRegistry) -> None:
        dlg = self._dialog(qapp, registry)
        assert dlg._list.count() == 0
        assert dlg._empty_label.isVisible() or dlg._empty_label.isHidden() is False
        dlg.close()

    def test_lists_saved_devices(self, qapp, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        registry.upsert("dev-2", device_name="Bar")  # non salvato
        dlg = self._dialog(qapp, registry)
        assert dlg._list.count() == 1
        assert "Foo" in dlg._list.item(0).text()
        dlg.close()

    def test_online_highlighted(self, qapp, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo", online=True)
        registry.upsert("dev-2", device_name="Bar")
        registry.set_saved("dev-1")
        registry.set_saved("dev-2")
        dlg = self._dialog(qapp, registry)
        assert dlg._list.count() == 2
        texts = [dlg._list.item(i).text() for i in range(2)]
        assert any("🟢" in t for t in texts), texts
        assert any("⚪" in t for t in texts), texts
        dlg.close()

    def test_rename(self, qapp, registry: DeviceRegistry, monkeypatch) -> None:
        registry.upsert("dev-1", device_name="Old")
        registry.set_saved("dev-1")
        dlg = self._dialog(qapp, registry)
        dlg._list.setCurrentRow(0)
        monkeypatch.setattr(
            "opendesk.ui.address_book_dialog.QInputDialog.getText",
            staticmethod(lambda *a, **k: ("New", True)),
        )
        dlg._on_rename()
        assert registry.get("dev-1").device_name == "New"  # type: ignore[union-attr]
        dlg.close()

    def test_remove(self, qapp, registry: DeviceRegistry, monkeypatch) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        dlg = self._dialog(qapp, registry)
        dlg._list.setCurrentRow(0)
        from PySide6.QtWidgets import QMessageBox

        monkeypatch.setattr(
            "opendesk.ui.address_book_dialog.QMessageBox.question",
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
        )
        dlg._on_remove()
        assert registry.get("dev-1") is not None  # entry kept (trust/secrets)
        assert registry.get("dev-1").saved is False  # type: ignore[union-attr]
        assert dlg._list.count() == 0
        dlg.close()

    def test_buttons_enabled_by_selection(self, qapp, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        dlg = self._dialog(qapp, registry)
        assert not dlg._btn_rename.isEnabled()
        assert not dlg._btn_remove.isEnabled()
        dlg._list.setCurrentRow(0)
        assert dlg._btn_rename.isEnabled()
        assert dlg._btn_remove.isEnabled()
        dlg.close()

    def test_rename_survives_relay_merge(
        self, qapp, registry: DeviceRegistry, monkeypatch
    ) -> None:
        registry.upsert("dev-1", device_name="Old")
        registry.set_saved("dev-1")
        dlg = self._dialog(qapp, registry)
        dlg._list.setCurrentRow(0)
        monkeypatch.setattr(
            "opendesk.ui.address_book_dialog.QInputDialog.getText",
            staticmethod(lambda *a, **k: ("New", True)),
        )
        dlg._on_rename()
        registry.merge_from_relay([{"device_id": "dev-1", "device_name": "Old"}])
        assert registry.get("dev-1").device_name == "New"  # type: ignore[union-attr]
        assert dlg._list.count() == 1
        assert "New" in dlg._list.item(0).text()
        dlg.close()

    def test_remove_survives_relay_merge(
        self, qapp, registry: DeviceRegistry, monkeypatch
    ) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        dlg = self._dialog(qapp, registry)
        dlg._list.setCurrentRow(0)
        from PySide6.QtWidgets import QMessageBox

        monkeypatch.setattr(
            "opendesk.ui.address_book_dialog.QMessageBox.question",
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
        )
        dlg._on_remove()
        registry.merge_from_relay([{"device_id": "dev-1", "device_name": "Foo"}])
        dlg.refresh()
        assert registry.get("dev-1").online is True  # type: ignore[union-attr]
        assert registry.get("dev-1").saved is False  # type: ignore[union-attr]
        assert dlg._list.count() == 0
        dlg.close()

    def test_connect_signal(self, qapp, registry: DeviceRegistry) -> None:
        registry.upsert("dev-1", device_name="Foo")
        registry.set_saved("dev-1")
        dlg = self._dialog(qapp, registry)
        dlg._list.setCurrentRow(0)
        received = []
        dlg.connection_requested.connect(lambda d, p: received.append(d))
        dlg._on_connect()
        assert received == ["dev-1"]
        dlg.close()


class TestMergeFromRelaySavesDevices:
    """I dispositivi appresi dal relay entrano nella rubrica."""

    def test_relay_device_saved(self, registry: DeviceRegistry) -> None:
        registry.merge_from_relay(
            [{"device_id": "dev-1", "device_name": "Foo", "session_id": "s"}]
        )
        assert [d.device_id for d in registry.saved()] == ["dev-1"]
        assert registry.saved()[0].online is True

    def test_relay_device_saved_persists(self, registry: DeviceRegistry) -> None:
        registry.merge_from_relay(
            [{"device_id": "dev-1", "device_name": "Foo", "session_id": "s"}]
        )
        reloaded = DeviceRegistry(path=registry._path)
        assert [d.device_id for d in reloaded.saved()] == ["dev-1"]

    def test_local_device_excluded(self, qapp, registry: DeviceRegistry) -> None:
        from opendesk.ui.address_book_dialog import AddressBookDialog

        registry.merge_from_relay(
            [
                {"device_id": "me", "device_name": "Local"},
                {"device_id": "other", "device_name": "Peer"},
            ]
        )
        dlg = AddressBookDialog(device_registry=registry, local_device_id="me")
        ids = [dlg._device_id(dlg._list.item(i)) for i in range(dlg._list.count())]
        assert ids == ["other"]
        dlg.close()

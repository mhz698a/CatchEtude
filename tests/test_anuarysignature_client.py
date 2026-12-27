import json

import pytest
from PyQt6.QtCore import QCoreApplication

import config
from anuarysignature_client import AnuarySignatureSyncClient


APP = QCoreApplication.instance() or QCoreApplication([])


def _make_client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "APPDATA_DIR", str(tmp_path))
    client = AnuarySignatureSyncClient()
    client._send_next = lambda: None
    return client


def test_secondary_notification_uses_explicit_field_without_primary_alias(
    tmp_path,
    monkeypatch,
):
    client = _make_client(tmp_path, monkeypatch)

    client.notify_character(
        str(tmp_path / "__Demo__.json"),
        "assets/second.png",
        "22. 01;alias;Demo;2000-01-01;24",
        2025,
        icon_field="icon_snd_path",
    )

    request = client._queue[0]
    assert request["cmd"] == "refresh_character"
    assert request["icon_field"] == "icon_snd_path"
    assert request["icon_value"] == "assets/second.png"
    assert "icon_path" not in request
    persisted = json.loads(client.pending_path.read_text(encoding="utf-8"))
    assert persisted == [request]
    client._retry_timer.stop()


def test_primary_notification_retains_legacy_icon_path_key(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)

    client.notify_character(
        str(tmp_path / "__Demo__.json"),
        "assets/main.png",
        "22. 01;alias;Demo;2000-01-01;24",
        2025,
    )

    request = client._queue[0]
    assert request["icon_field"] == "icon_path"
    assert request["icon_value"] == "assets/main.png"
    assert request["icon_path"] == "assets/main.png"
    client._retry_timer.stop()


def test_notification_rejects_unapproved_credential_fields(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)

    with pytest.raises(ValueError, match="Campo de icono"):
        client.notify_character(
            str(tmp_path / "__Demo__.json"),
            "assets/background.png",
            "22. 01;alias;Demo;2000-01-01;24",
            2025,
            icon_field="background_path",
        )

    assert client._queue == []
    client._retry_timer.stop()

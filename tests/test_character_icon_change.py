import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from PyQt6.QtGui import QImage, QColor

import character_icon_change as icon_change
from character_icon_change import (
    CharacterIconMoveWorker,
    CharacterIconPathUndoWorker,
    get_active_image_path,
    restore_character_icon_path,
)


def _make_character_folder(root: Path):
    folder = (
        root / "2025" / "22. album"
        / "22. 01;alias;Demo;2000-01-01;24"
    )
    folder.mkdir(parents=True)
    credential = folder / "__Demo__.json"
    old_icon = folder / "old.png"
    old_icon.write_bytes(b"old-image")
    credential.write_text(
        json.dumps({
            "character_data": {
                "name": "Demo",
                "alterego": "alias",
                "icon_path": old_icon.name,
            }
        }),
        encoding="utf-8",
    )
    return folder, credential, old_icon


def test_character_icon_move_updates_json_and_can_be_undone(tmp_path):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "selected.png"
    source.write_bytes(b"new-image")
    worker = CharacterIconMoveWorker(
        source,
        folder,
        decision_id=2,
        display_base=tmp_path / "2025",
    )
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    assert len(results) == 1
    result = results[0]
    destination = Path(result["destination"])
    assert destination.parent == folder
    assert destination.read_bytes() == b"new-image"
    assert not source.exists()

    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == destination.name
    assert result["metadata"]["character_icon_change"]["old_icon_path"] == old_icon.name

    shutil.move(str(destination), str(source))
    restore_character_icon_path(credential, old_icon.name)
    restored = json.loads(credential.read_text(encoding="utf-8"))
    assert restored["character_data"]["icon_path"] == old_icon.name
    assert source.exists()


def test_secondary_icon_move_updates_only_secondary_field_and_can_be_undone(tmp_path):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "second-selected.png"
    source.write_bytes(b"secondary-image")
    worker = CharacterIconMoveWorker(
        source,
        folder,
        decision_id=2,
        display_base=tmp_path / "2025",
        icon_field="icon_snd_path",
    )
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    result = results[0]
    destination = Path(result["destination"])
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == old_icon.name
    assert payload["character_data"]["icon_snd_path"] == destination.name
    assert result["icon_field"] == "icon_snd_path"
    assert result["metadata"]["character_icon_change"]["icon_field"] == "icon_snd_path"

    shutil.move(str(destination), str(source))
    undo = CharacterIconPathUndoWorker(credential, "", icon_field="icon_snd_path")
    undo_results = []
    undo.completed.connect(lambda ok, message: undo_results.append((ok, message)))
    undo.run()

    assert undo_results == [(True, "")]
    restored = json.loads(credential.read_text(encoding="utf-8"))
    assert restored["character_data"]["icon_path"] == old_icon.name
    assert restored["character_data"]["icon_snd_path"] == ""
    assert source.is_file()


def test_secondary_icon_can_reference_nested_image_without_moving_it(tmp_path):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    nested = folder / "assets"
    nested.mkdir()
    selected = nested / "second.png"
    selected.write_bytes(b"secondary-image")
    worker = CharacterIconMoveWorker(
        selected,
        folder,
        2,
        tmp_path / "2025",
        icon_field="icon_snd_path",
    )
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    assert results[0]["file_moved"] is False
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == old_icon.name
    assert payload["character_data"]["icon_snd_path"] == "assets/second.png"
    assert selected.read_bytes() == b"secondary-image"


def test_icon_restore_rejects_unsupported_credential_field(tmp_path):
    _folder, credential, _old_icon = _make_character_folder(tmp_path)
    try:
        restore_character_icon_path(credential, "bad.png", "background_path")
    except ValueError as error:
        assert "Campo de icono" in str(error)
    else:
        raise AssertionError("Unsupported icon field must be rejected")


def test_internal_icon_selection_preserves_original_filename(tmp_path):
    folder, credential, _old_icon = _make_character_folder(tmp_path)
    nested_folder = folder / "assets"
    nested_folder.mkdir()
    source = nested_folder / "selected.png"
    source.write_bytes(b"new-image")
    worker = CharacterIconMoveWorker(source, folder, 2, tmp_path / "2025")
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    result = results[0]
    assert result["file_moved"] is False
    assert Path(result["destination"]) == source
    assert source.exists()
    assert source.read_bytes() == b"new-image"
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == "assets/selected.png"


def test_character_icon_move_leaves_source_untouched_when_credential_is_invalid(tmp_path):
    folder = (
        tmp_path / "2025" / "22. album"
        / "22. 01;alias;Demo;2000-01-01;24"
    )
    folder.mkdir(parents=True)
    (folder / "__Demo__.json").write_text("{broken", encoding="utf-8")
    source = tmp_path / "selected.png"
    source.write_bytes(b"new-image")
    worker = CharacterIconMoveWorker(source, folder, 2, tmp_path / "2025")
    errors = []
    worker.failed.connect(errors.append)

    worker.run()

    assert errors
    assert source.exists()
    assert not list(folder.glob("selected*"))



def test_character_icon_move_rejects_icons_over_structure_backup_limit(tmp_path):
    from character_icon_change import MAX_ICON_BYTES

    folder, _credential, _old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "too-large.png"
    with source.open("wb") as stream:
        stream.truncate(MAX_ICON_BYTES + 1)
    worker = CharacterIconMoveWorker(source, folder, 2, tmp_path / "2025")
    errors = []
    worker.failed.connect(errors.append)

    worker.run()

    assert errors
    assert "25 MiB" in errors[0]
    assert source.exists()
    assert not list(folder.glob("too-large*"))



def test_internal_character_image_is_assigned_without_moving_or_renaming(tmp_path):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    nested_folder = folder / "assets"
    nested_folder.mkdir()
    selected = nested_folder / "portrait.png"
    selected.write_bytes(b"selected-image")
    original_stat = selected.stat()
    worker = CharacterIconMoveWorker(selected, folder, 2, tmp_path / "2025")
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    result = results[0]
    assert result["file_moved"] is False
    assert result["source"] == str(selected.resolve())
    assert result["destination"] == str(selected.resolve())
    assert selected.exists()
    assert selected.read_bytes() == b"selected-image"
    assert selected.stat().st_mtime_ns == original_stat.st_mtime_ns

    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == "assets/portrait.png"
    assert result["metadata"]["character_icon_change"]["file_moved"] is False

    undo = CharacterIconPathUndoWorker(credential, old_icon.name)
    undo_results = []
    undo.completed.connect(lambda ok, message: undo_results.append((ok, message)))
    undo.run()

    assert undo_results == [(True, "")]
    restored = json.loads(credential.read_text(encoding="utf-8"))
    assert restored["character_data"]["icon_path"] == old_icon.name
    assert selected.exists()
    assert selected.read_bytes() == b"selected-image"



def test_active_image_path_requires_user_deciding_and_supported_file(tmp_path):
    image_path = tmp_path / "active.png"
    image = QImage(24, 24, QImage.Format.Format_ARGB32)
    image.fill(QColor("blue"))
    assert image.save(str(image_path))

    state_manager = SimpleNamespace(
        current_state=lambda: SimpleNamespace(name="USER_DECIDING")
    )
    main_window = SimpleNamespace(
        filepath=image_path,
        state_manager=state_manager,
    )

    assert get_active_image_path(main_window) == image_path

    state_manager.current_state = lambda: SimpleNamespace(name="IDLE")
    assert get_active_image_path(main_window) is None

    state_manager.current_state = lambda: SimpleNamespace(name="USER_DECIDING")
    non_image = tmp_path / "active.mp4"
    non_image.write_bytes(b"video")
    main_window.filepath = non_image
    assert get_active_image_path(main_window) is None


def test_active_image_move_validates_real_image_content_and_updates_icon(tmp_path):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "active.png"
    image = QImage(48, 32, QImage.Format.Format_ARGB32)
    image.fill(QColor("green"))
    assert image.save(str(source))

    worker = CharacterIconMoveWorker(
        source,
        folder,
        2,
        tmp_path / "2025",
        require_valid_image=True,
    )
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    assert len(results) == 1
    destination = Path(results[0]["destination"])
    assert destination.parent == folder
    assert destination.is_file()
    assert not source.exists()
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == destination.name
    assert results[0]["file_moved"] is True
    assert old_icon.exists()


def test_active_image_move_rejects_fake_image_extension_without_moving_source(tmp_path):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "not-really-an-image.png"
    source.write_bytes(b"this is not an image")

    worker = CharacterIconMoveWorker(
        source,
        folder,
        2,
        tmp_path / "2025",
        require_valid_image=True,
    )
    errors = []
    worker.failed.connect(errors.append)

    worker.run()

    assert errors
    assert "no es una imagen válida" in errors[0]
    assert source.exists()
    assert not (folder / source.name).exists()
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == old_icon.name



def test_active_image_move_retries_sharing_violation_and_persists_verified_path(
    tmp_path, monkeypatch
):
    folder, credential, _old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "active.png"
    image = QImage(48, 32, QImage.Format.Format_ARGB32)
    image.fill(QColor("purple"))
    assert image.save(str(source))

    real_move = icon_change.shutil.move
    attempts = 0

    def move_with_transient_lock(src, dst):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            icon_change.shutil.copy2(src, dst)
            error = PermissionError("sharing violation")
            error.winerror = 32
            raise error
        if attempts == 2:
            error = PermissionError("sharing violation")
            error.winerror = 32
            raise error
        return real_move(src, dst)

    original_write = icon_change._atomic_write_json
    written_paths = []

    def write_only_after_move(path, payload):
        relative = payload["character_data"]["icon_path"]
        assigned_file = Path(path).parent / relative
        assert assigned_file.is_file()
        assert not source.exists()
        written_paths.append(relative)
        return original_write(path, payload)

    monkeypatch.setattr(icon_change.shutil, "move", move_with_transient_lock)
    monkeypatch.setattr(icon_change.time, "sleep", lambda _delay: None)
    monkeypatch.setattr(icon_change, "_atomic_write_json", write_only_after_move)

    worker = CharacterIconMoveWorker(
        source,
        folder,
        2,
        tmp_path / "2025",
        require_valid_image=True,
    )
    results = []
    errors = []
    worker.completed.connect(results.append)
    worker.failed.connect(errors.append)

    worker.run()

    assert not errors
    assert len(results) == 1
    assert attempts == 3
    destination = Path(results[0]["destination"])
    assert destination.is_file()
    assert destination.parent == folder
    assert written_paths == [destination.relative_to(folder).as_posix()]
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == written_paths[0]


def test_active_image_move_preserves_source_when_windows_lock_persists(
    tmp_path, monkeypatch
):
    folder, credential, old_icon = _make_character_folder(tmp_path)
    source = tmp_path / "locked.png"
    image = QImage(32, 32, QImage.Format.Format_ARGB32)
    image.fill(QColor("orange"))
    assert image.save(str(source))

    attempts = []

    def always_locked(_src, _dst):
        attempts.append(True)
        error = PermissionError("sharing violation")
        error.winerror = 32
        raise error

    monkeypatch.setattr(icon_change.shutil, "move", always_locked)
    monkeypatch.setattr(icon_change.time, "sleep", lambda _delay: None)
    monkeypatch.setattr(icon_change, "MOVE_LOCK_RETRY_ATTEMPTS", 3)

    worker = CharacterIconMoveWorker(
        source,
        folder,
        2,
        tmp_path / "2025",
        require_valid_image=True,
    )
    errors = []
    worker.failed.connect(errors.append)

    worker.run()

    assert len(errors) == 1
    assert "WinError 32" in errors[0]
    assert len(attempts) == 3
    assert source.is_file()
    assert not (folder / source.name).exists()
    payload = json.loads(credential.read_text(encoding="utf-8"))
    assert payload["character_data"]["icon_path"] == old_icon.name

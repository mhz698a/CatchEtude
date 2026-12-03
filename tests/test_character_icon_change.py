import json
import shutil
from pathlib import Path

from character_icon_change import (
    CharacterIconMoveWorker,
    CharacterIconPathUndoWorker,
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

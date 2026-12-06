"""Persistent registry for user-pinned destination folders.

Pinned folders are independent from classification decisions and never own the
physical directories they reference. Removing an entry only unpins its path.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

import config


class PinnedFolderRegistry:
    """Store pinned destination folders in a dedicated AppData JSON file."""

    SCHEMA_VERSION = 1
    FACTORY_CONFLICTS_ID = "builtin-conflicts"

    def __init__(
        self,
        settings_path: Path | str | None = None,
        conflicts_path: Path | str | None = None,
    ) -> None:
        self.settings_path = Path(
            settings_path
            if settings_path is not None
            else config.APPDATA_DIR / "pinned_folders.json"
        )
        configured_conflicts = (
            conflicts_path if conflicts_path is not None else config.CONFLICTS
        )
        self.conflicts_path = self._absolute_path(configured_conflicts)
        self.folders: list[dict[str, Any]] = []
        self.load_error: str | None = None
        self.last_save_error: str | None = None
        self.load()

    @staticmethod
    def _absolute_path(path: Path | str) -> Path:
        return Path(path).expanduser().resolve(strict=False)

    @classmethod
    def _path_key(cls, path: Path | str) -> str:
        return os.path.normcase(str(cls._absolute_path(path))).casefold()

    def _default_folders(self) -> list[dict[str, Any]]:
        return [{
            "id": self.FACTORY_CONFLICTS_ID,
            "name": self.conflicts_path.name or "_conflicts",
            "path": str(self.conflicts_path),
            "kind": "conflicts",
        }]

    @staticmethod
    def _validate_record(record: Any) -> dict[str, Any]:
        if not isinstance(record, dict):
            raise ValueError("Each pinned folder must be an object.")

        folder_id = record.get("id")
        name = record.get("name")
        path = record.get("path")
        kind = record.get("kind", "custom")
        if not isinstance(folder_id, str) or not folder_id.strip():
            raise ValueError("Pinned folder ID must be a non-empty string.")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Pinned folder name must be a non-empty string.")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Pinned folder path must be a non-empty string.")
        if not Path(path).is_absolute():
            raise ValueError("Pinned folder paths must be absolute.")
        if kind not in {"conflicts", "custom"}:
            raise ValueError("Unsupported pinned folder kind.")

        return {
            "id": folder_id,
            "name": name.strip(),
            "path": str(Path(path)),
            "kind": kind,
        }

    @classmethod
    def _validate_folders(cls, folders: Any) -> list[dict[str, Any]]:
        if not isinstance(folders, list):
            raise ValueError("Pinned folder registry must contain a folders array.")

        validated = []
        seen_ids = set()
        seen_paths = set()
        for raw in folders:
            record = cls._validate_record(raw)
            if record["id"] in seen_ids:
                raise ValueError(f"Duplicate pinned folder ID: {record['id']}")
            path_key = cls._path_key(record["path"])
            if path_key in seen_paths:
                raise ValueError(f"Duplicate pinned folder path: {record['path']}")
            seen_ids.add(record["id"])
            seen_paths.add(path_key)
            validated.append(record)
        return validated

    def load(self) -> None:
        """Load the registry, creating the factory entry only on first run."""
        self.load_error = None
        if not self.settings_path.exists():
            self.folders = self._default_folders()
            self.save()
            return

        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Pinned folder file must contain a JSON object.")
            if data.get("schema_version") != self.SCHEMA_VERSION:
                raise ValueError("Unsupported pinned folder registry schema.")
            self.folders = self._validate_folders(data.get("folders"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self.load_error = str(exc)
            # Do not overwrite a damaged or newer registry file automatically.
            self.folders = self._default_folders()

    def save(self) -> bool:
        """Write the registry atomically without changing any physical folder."""
        self.last_save_error = None
        temporary_path: Path | None = None
        try:
            folders = self._validate_folders(self.folders)
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=self.settings_path.name + ".",
                suffix=".tmp",
                dir=str(self.settings_path.parent),
            )
            temporary_path = Path(temporary_name)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(
                    {"schema_version": self.SCHEMA_VERSION, "folders": folders},
                    stream,
                    ensure_ascii=False,
                    indent=4,
                )
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, self.settings_path)
            temporary_path = None
            self.folders = folders
            return True
        except (OSError, ValueError, TypeError) as exc:
            self.last_save_error = str(exc)
            return False
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def get_folders(self) -> list[dict[str, Any]]:
        """Return a detached copy in registry order."""
        return copy.deepcopy(self.folders)

    def get_folder(self, folder_id: str) -> dict[str, Any] | None:
        folder = next((item for item in self.folders if item["id"] == folder_id), None)
        return copy.deepcopy(folder) if folder is not None else None

    def add_folder(self, path: Path | str) -> dict[str, Any]:
        """Pin an existing directory using a stable generated ID."""
        candidate = self._absolute_path(path)
        if not candidate.exists():
            raise FileNotFoundError(candidate)
        if not candidate.is_dir():
            raise NotADirectoryError(candidate)

        candidate_key = self._path_key(candidate)
        if any(self._path_key(item["path"]) == candidate_key for item in self.folders):
            raise ValueError(f"Folder is already pinned: {candidate}")

        record = {
            "id": uuid.uuid4().hex,
            "name": candidate.name,
            "path": str(candidate),
            "kind": "custom",
        }
        self.folders.append(record)
        if not self.save():
            self.folders.pop()
            raise OSError(self.last_save_error or "Could not save pinned folder registry.")
        return copy.deepcopy(record)

    def unpin_folder(self, folder_id: str) -> dict[str, Any] | None:
        """Remove a registry entry only; never delete or move its directory."""
        index = next(
            (i for i, item in enumerate(self.folders) if item["id"] == folder_id),
            None,
        )
        if index is None:
            return None

        removed = self.folders.pop(index)
        if not self.save():
            self.folders.insert(index, removed)
            raise OSError(self.last_save_error or "Could not save pinned folder registry.")
        return copy.deepcopy(removed)

    def update_folder_path(self, folder_id: str, path: Path | str) -> dict[str, Any]:
        """Update a registered path while retaining its stable ID.

        This is the registry primitive required by the later physical-rename UI.
        It does not itself rename or create a directory.
        """
        candidate = self._absolute_path(path)
        if not candidate.exists() or not candidate.is_dir():
            raise NotADirectoryError(candidate)

        index = next(
            (i for i, item in enumerate(self.folders) if item["id"] == folder_id),
            None,
        )
        if index is None:
            raise KeyError(folder_id)

        candidate_key = self._path_key(candidate)
        if any(
            i != index and self._path_key(item["path"]) == candidate_key
            for i, item in enumerate(self.folders)
        ):
            raise ValueError(f"Folder is already pinned: {candidate}")

        previous = copy.deepcopy(self.folders[index])
        self.folders[index]["path"] = str(candidate)
        self.folders[index]["name"] = candidate.name
        if not self.save():
            self.folders[index] = previous
            raise OSError(self.last_save_error or "Could not save pinned folder registry.")
        return self.get_folder(folder_id)

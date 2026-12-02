"""In-process character data loading for CatchEtude.

The service owns a single-worker pool so directory enumeration never blocks the
Qt UI and rapid year changes cancel obsolete requests without spawning multiple
Python processes or unbounded background threads.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from dateutil.relativedelta import relativedelta
from PyQt6 import QtCore

import config
from character_cache_mgr import CharacterCacheManager
from character_metadata import parse_character_folder_metadata


class CharacterLoadSignals(QtCore.QObject):
    """Signals emitted by a background year-load task."""

    loaded = QtCore.pyqtSignal(int, object)
    failed = QtCore.pyqtSignal(int, str)
    finished = QtCore.pyqtSignal(int)


class CharacterLoadTask(QtCore.QRunnable):
    """Enumerate character folders and assemble model records off the UI thread."""

    def __init__(
        self,
        year: int,
        generation: int,
        pause_event: threading.Event,
        cancel_event: threading.Event,
    ):
        super().__init__()
        self.setAutoDelete(False)
        self.year = int(year)
        self.generation = int(generation)
        self.pause_event = pause_event
        self.cancel_event = cancel_event
        self.signals = CharacterLoadSignals()

    def _wait_if_paused(self) -> bool:
        while not self.cancel_event.is_set():
            if self.pause_event.wait(0.1):
                return not self.cancel_event.is_set()
        return False

    @staticmethod
    def _safe_nonnegative_int(value: Any, default: int = 0) -> int:
        try:
            return max(0, int(value))
        except (TypeError, ValueError, OverflowError):
            return default

    def _format_age(self, birthday_iso: str) -> str:
        try:
            birthday = datetime.fromisoformat(birthday_iso)
        except (TypeError, ValueError):
            birthday = datetime(1970, 1, 1)

        if birthday.year == 1970:
            return ""

        delta = relativedelta(datetime.now(), birthday)
        return f"{delta.years}a {delta.months}m {delta.days}d"

    def _find_character_root(self, year_dir: Path) -> Path | None:
        images_folder = str(config.IMAGES_FOLDER or "").strip().casefold()
        if not images_folder or not year_dir.is_dir():
            return None

        prefix = f"{max(0, self.year - 2003):02d}"
        candidates: list[Path] = []
        try:
            with os.scandir(year_dir) as entries:
                for entry in entries:
                    if self.cancel_event.is_set():
                        return None
                    try:
                        if (
                            entry.is_dir(follow_symlinks=False)
                            and images_folder in entry.name.casefold()
                        ):
                            candidates.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError as exc:
            logging.warning(
                "Could not enumerate character root for year %s at %s: %s",
                self.year,
                year_dir,
                exc,
            )
            return None

        if not candidates:
            return None

        # Prefer the year-prefixed album folder, then keep a deterministic
        # fallback for installations whose album folder has another name.
        return next(
            (path for path in candidates if prefix in path.name.casefold()),
            candidates[0],
        )

    def _build_items(self) -> list[dict[str, Any]]:
        year_dir = Path(config.BASE_INTERNAL) / str(self.year)
        root_path = self._find_character_root(year_dir)
        if root_path is None or self.cancel_event.is_set():
            return []

        cache = CharacterCacheManager(self.year)
        active_paths: set[str] = set()
        items: list[dict[str, Any]] = []

        try:
            with os.scandir(root_path) as entries:
                folders = sorted(
                    (entry for entry in entries if entry.is_dir(follow_symlinks=False)),
                    key=lambda entry: entry.name.casefold(),
                )
        except OSError as exc:
            logging.warning(
                "Could not enumerate character folders for year %s at %s: %s",
                self.year,
                root_path,
                exc,
            )
            return []

        for entry in folders:
            if not self._wait_if_paused():
                return []

            folder_path = entry.path
            active_paths.add(folder_path)
            cached = cache.get_folder_data(folder_path)

            # The folder name remains the canonical metadata source. Cache
            # records supply only previously calculated folder statistics and
            # the age/size strings used by the existing CharacterEntry model.
            metadata = parse_character_folder_metadata(entry.name)
            if isinstance(cached, dict):
                cached_metadata = cached.get("metadata")
                if isinstance(cached_metadata, dict):
                    for key in ("num", "origin_age"):
                        if key in cached_metadata:
                            metadata[key] = self._safe_nonnegative_int(
                                cached_metadata[key],
                                metadata[key],
                            )
                    for key in ("alter", "name", "birthday_iso"):
                        value = cached_metadata.get(key)
                        if value is not None:
                            metadata[key] = str(value)

            age_str = (
                str(cached.get("age_str"))
                if isinstance(cached, dict) and cached.get("age_str")
                else self._format_age(metadata["birthday_iso"])
            )
            if isinstance(cached, dict):
                file_count = self._safe_nonnegative_int(cached.get("file_count"))
                total_size = self._safe_nonnegative_int(cached.get("total_size"))
                size_mb_str = str(
                    cached.get("size_mb_str")
                    or f"{total_size / (1024 * 1024):.1f} MB"
                )
            else:
                file_count = 0
                total_size = 0
                size_mb_str = "..."

            items.append({
                "year": self.year,
                "num": self._safe_nonnegative_int(metadata.get("num")),
                "alter": str(metadata.get("alter", "")),
                "name": str(metadata.get("name", "_")),
                "birthday_iso": str(metadata.get("birthday_iso", "1970-01-01")),
                "origin_age": self._safe_nonnegative_int(metadata.get("origin_age")),
                "file_count": file_count,
                "total_size": total_size,
                "path": folder_path,
                "age_str": age_str,
                "size_mb_str": size_mb_str,
            })

        if not self.cancel_event.is_set():
            # Remove cache entries for folders that no longer exist. The cache
            # remains shared with Folder Properties, which owns statistics writes.
            cache.remove_stale_entries(active_paths)
            cache.save()

        return items

    @QtCore.pyqtSlot()
    def run(self) -> None:
        try:
            if self._wait_if_paused():
                items = self._build_items()
                if not self.cancel_event.is_set():
                    self.signals.loaded.emit(self.generation, items)
        except Exception as exc:
            logging.exception(
                "Character data loading failed for year %s",
                self.year,
            )
            if not self.cancel_event.is_set():
                self.signals.failed.emit(self.generation, str(exc))
        finally:
            self.signals.finished.emit(self.generation)


class CharacterDataService(QtCore.QObject):
    """Own the in-process worker pool and control active character scans."""

    loaded = QtCore.pyqtSignal(int, object)
    failed = QtCore.pyqtSignal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._pool.setExpiryTimeout(30000)
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._tasks: dict[int, CharacterLoadTask] = {}
        self._active_generation = 0
        self._closed = False

    def request_load(self, year: int, generation: int) -> None:
        if self._closed:
            logging.warning("Ignoring character load request after service shutdown")
            return

        self._active_generation = int(generation)
        for task in self._tasks.values():
            task.cancel_event.set()

        task = CharacterLoadTask(
            year=year,
            generation=generation,
            pause_event=self._pause_event,
            cancel_event=threading.Event(),
        )
        self._tasks[int(generation)] = task
        task.signals.loaded.connect(self._on_task_loaded)
        task.signals.failed.connect(self._on_task_failed)
        task.signals.finished.connect(self._on_task_finished)
        self._pool.start(task)

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    @QtCore.pyqtSlot(int, object)
    def _on_task_loaded(self, generation: int, items: list[dict[str, Any]]) -> None:
        if self._closed or generation != self._active_generation:
            return
        self.loaded.emit(generation, items)

    @QtCore.pyqtSlot(int, str)
    def _on_task_failed(self, generation: int, message: str) -> None:
        if self._closed or generation != self._active_generation:
            return
        self.failed.emit(generation, message)

    @QtCore.pyqtSlot(int)
    def _on_task_finished(self, generation: int) -> None:
        self._tasks.pop(generation, None)

    def shutdown(self, timeout_ms: int = 10000) -> bool:
        if self._closed:
            return True

        self._closed = True
        self.resume()
        for task in self._tasks.values():
            task.cancel_event.set()

        completed = self._pool.waitForDone(max(0, int(timeout_ms)))
        if not completed:
            logging.warning(
                "Character worker pool did not stop within %s ms",
                timeout_ms,
            )
        self._tasks.clear()
        return completed

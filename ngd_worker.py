"""Background worker for the standalone Newgrounds audio downloader."""

from __future__ import annotations

import os
import re
import traceback
from pathlib import Path

import requests
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3NoHeaderError
from mutagen.mp3 import MP3
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

from ngd_extract import HEADERS, NGError, extract_ng
from wctime import setctime_blocking


_ID_RE = re.compile(r"\\(ID:\\s*\\d+\\)$")


def _sanitize_filename(name: str) -> str:
    cleaned = "".join(char for char in name if char not in r'<>:"/\\|?*').strip()
    return cleaned.rstrip(". ")


def ensure_ng_id_in_title(title: str, song_id: str) -> str:
    if not title:
        return f"(ID: {song_id})"
    title = title.rstrip()
    if _ID_RE.search(title):
        return title
    return f"{title} (ID: {song_id})"


def add_eta_suffix(filename: str) -> str:
    name, extension = os.path.splitext(filename)
    name = name.rstrip()
    if name.endswith(" (η)"):
        return filename
    return f"{name} (η){extension}"


def _available_destination(directory: Path, filename: str) -> Path:
    """Choose a free filename instead of overwriting an existing Downloads item."""
    candidate = directory / filename
    if not candidate.exists():
        return candidate

    stem, extension = candidate.stem, candidate.suffix
    for number in range(2, 10_000):
        candidate = directory / f"{stem} ({number}){extension}"
        if not candidate.exists():
            return candidate

    raise FileExistsError(f"No hay nombre libre para {filename}")


def apply_ng_metadata(
    mp3_path: str,
    title: str,
    artist: str | None,
) -> None:
    try:
        try:
            audio = EasyID3(mp3_path)
        except ID3NoHeaderError:
            audio = MP3(mp3_path, ID3=EasyID3)
            audio.add_tags()

        changed = False
        current_title = audio.get("title", [""])[0].strip()
        if not current_title:
            audio["title"] = title
            changed = True

        current_artist = audio.get("artist", [""])[0].strip()
        if artist and not current_artist:
            audio["artist"] = artist
            changed = True

        if changed:
            audio.save()
    except Exception:
        # Metadata is supplementary; a tagging failure must not discard the MP3.
        pass


class NGDownloadWorker(QObject):
    started = pyqtSignal()
    log = pyqtSignal(str)
    progress = pyqtSignal(int, int)
    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, task_id: int, song_id: str, dest_path: str):
        super().__init__()
        self.task_id = int(task_id)
        self.song_id = str(song_id)
        self.dest_path = str(dest_path)
        self._cancel = False

    def cancel(self) -> None:
        """Request cancellation; the streaming loop removes its partial file."""
        self._cancel = True

    stop = cancel

    @pyqtSlot()
    def run(self) -> None:
        self.started.emit()

        try:
            meta = extract_ng(self.song_id)
        except NGError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            self.log.emit(traceback.format_exc())
            self.failed.emit(f"No se pudo obtener la información de Newgrounds: {exc}")
            return

        if self._cancel:
            self.finished.emit({"task_id": self.task_id, "cancelled": True})
            return

        mp3_url = meta.get("mp3_url")
        if not mp3_url:
            self.failed.emit("mp3_url no encontrado")
            return

        raw_title = (meta.get("title") or f"ng_{self.song_id}").rstrip()
        artist = meta.get("artist")
        tag_title = ensure_ng_id_in_title(raw_title, self.song_id)
        safe_title = _sanitize_filename(raw_title) or f"newgrounds_{self.song_id}"
        filename = add_eta_suffix(f"{safe_title}.mp3")

        destination_directory = Path(self.dest_path).expanduser()
        try:
            destination_directory.mkdir(parents=True, exist_ok=True)
            destination = _available_destination(destination_directory, filename)
        except Exception as exc:
            self.failed.emit(f"No se pudo preparar Downloads: {exc}")
            return

        temporary_path = Path(str(destination) + ".part")
        self.log.emit(f"Destino: {destination_directory}")
        self.log.emit(f"Archivo: {destination.name}")

        try:
            with requests.get(
                mp3_url,
                headers=HEADERS,
                stream=True,
                timeout=30,
            ) as response:
                response.raise_for_status()
                total = int(response.headers.get("Content-Length") or 0) or 0
                downloaded = 0

                with temporary_path.open("wb") as output:
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        if self._cancel:
                            output.close()
                            temporary_path.unlink(missing_ok=True)
                            self.finished.emit({
                                "task_id": self.task_id,
                                "cancelled": True,
                            })
                            return

                        if not chunk:
                            continue

                        output.write(chunk)
                        downloaded += len(chunk)
                        self.progress.emit(downloaded, total)

            # Never delete a pre-existing download. If another process created
            # the first candidate during the transfer, find a new free name.
            if destination.exists():
                destination = _available_destination(
                    destination_directory,
                    destination.name,
                )
            os.replace(temporary_path, destination)

            apply_ng_metadata(str(destination), tag_title, artist)

            timestamp = meta.get("last_modified_ts")
            if timestamp:
                try:
                    os.utime(destination, (timestamp, timestamp))
                    setctime_blocking(str(destination), timestamp)
                except Exception:
                    self.log.emit(
                        "Aviso: no se pudo conservar la fecha original del audio."
                    )

            self.log.emit("Finalizado con éxito.")
            self.finished.emit({
                "task_id": self.task_id,
                "filepath": str(destination),
                "cancelled": False,
            })
        except Exception as exc:
            try:
                temporary_path.unlink(missing_ok=True)
            except Exception:
                pass

            self.log.emit(traceback.format_exc())
            self.failed.emit(str(exc))

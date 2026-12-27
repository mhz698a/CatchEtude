"""Transactional character icon move and credential update."""
from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import time
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal, QSize, Qt, QFile, QIODevice
from PyQt6.QtGui import QImageReader

from character_icon_mgr import resolve_character_credential_path


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
MAX_ICON_BYTES = 25 * 1024 * 1024
MOVE_LOCK_RETRY_ATTEMPTS = 24
MOVE_LOCK_RETRY_DELAY_SECONDS = 0.25


def get_active_image_path(main_window) -> Path | None:
    """Return the active queue file only while CatchEtude is awaiting a decision."""
    state_manager = getattr(main_window, "state_manager", None)
    if state_manager is None:
        return None
    try:
        state = state_manager.current_state()
    except Exception:
        return None
    if getattr(state, "name", "") != "USER_DECIDING":
        return None

    raw_path = getattr(main_window, "filepath", None)
    if not raw_path:
        return None
    try:
        path = Path(raw_path).expanduser()
        if path.suffix.lower() not in IMAGE_EXTENSIONS or not path.is_file():
            return None
    except (OSError, TypeError, ValueError):
        return None
    return path


def _is_plain_file(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return False
    if getattr(info, "st_file_attributes", 0) & 0x400:
        return False
    return stat.S_ISREG(info.st_mode)


def _move_with_sharing_retry(source: Path, destination: Path) -> Path:
    """Move a file, retrying transient Windows sharing/lock violations.

    shutil.move can copy the destination before failing to unlink a locked
    source on cross-volume moves. Remove that partial copy before retrying so
    a failed operation never leaves an unregistered duplicate in the character
    folder.
    """
    source = Path(source)
    destination = Path(destination)

    for attempt in range(MOVE_LOCK_RETRY_ATTEMPTS):
        try:
            return Path(shutil.move(str(source), str(destination)))
        except OSError as error:
            winerror = getattr(error, "winerror", None)
            if winerror not in (32, 33):
                raise

            if not source.exists() and destination.is_file():
                return destination

            if source.exists() and destination.exists():
                try:
                    destination.unlink()
                except OSError as cleanup_error:
                    raise PermissionError(
                        "Windows mantiene bloqueada la imagen y no se pudo "
                        f"retirar la copia parcial: {destination}"
                    ) from cleanup_error

            if attempt + 1 >= MOVE_LOCK_RETRY_ATTEMPTS:
                raise PermissionError(
                    "Windows mantiene la imagen en uso (WinError "
                    f"{winerror}). Cierra la aplicación que la está usando "
                    "y vuelve a intentar la asignación."
                ) from error

            time.sleep(MOVE_LOCK_RETRY_DELAY_SECONDS)

    raise RuntimeError("No se pudo completar el movimiento de la imagen.")


def _atomic_write_json(path: Path, payload: dict) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=4)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink(missing_ok=True)


def restore_character_icon_path(
    credential_path: str | Path,
    icon_path: str,
    icon_field: str = "icon_path",
) -> None:
    """Restore one supported character icon field after its matching move is undone."""
    if icon_field not in {"icon_path", "icon_snd_path"}:
        raise ValueError(f"Campo de icono no permitido: {icon_field}")
    credential = Path(credential_path).expanduser().resolve(strict=True)
    if not _is_plain_file(credential):
        raise ValueError("La credencial no es un archivo JSON regular.")
    payload = json.loads(credential.read_text(encoding="utf-8"))
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("character_data"), dict)
    ):
        raise ValueError("La credencial no contiene character_data.")
    payload["character_data"][icon_field] = str(icon_path or "")
    _atomic_write_json(credential, payload)


class CharacterIconMoveWorker(QThread):
    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        source_path: str | Path,
        character_folder: str | Path,
        decision_id: int,
        display_base: str | Path,
        parent=None,
        require_valid_image: bool = False,
        icon_field: str = "icon_path",
    ):
        super().__init__(parent)
        self.source_path = Path(source_path)
        self.character_folder = Path(character_folder)
        self.decision_id = int(decision_id)
        self.display_base = Path(display_base)
        self.require_valid_image = bool(require_valid_image)
        self.icon_field = str(icon_field or "icon_path").strip()
        if self.icon_field not in {"icon_path", "icon_snd_path"}:
            raise ValueError(f"Campo de icono no permitido: {self.icon_field}")

    @staticmethod
    def _destination_for(source: Path, folder: Path) -> Path:
        candidate = folder / source.name
        if candidate.exists() or os.path.normcase(str(candidate)) == os.path.normcase(str(source)):
            stem = source.stem
            suffix = source.suffix
            index = 1
            while True:
                label = "icon" if index == 1 else f"icon {index}"
                candidate = folder / f"{stem} ({label}){suffix}"
                if not candidate.exists() and (
                    os.path.normcase(str(candidate)) != os.path.normcase(str(source))
                ):
                    return candidate
                index += 1
        return candidate

    def run(self) -> None:
        moved = False
        source = self.source_path
        destination = None
        try:
            source = source.expanduser().resolve(strict=True)
            folder = self.character_folder.expanduser().resolve(strict=True)
            if not folder.is_dir():
                raise ValueError("La carpeta del personaje ya no está disponible.")
            if not _is_plain_file(source):
                raise ValueError("La imagen seleccionada no es un archivo regular.")
            if source.suffix.lower() not in IMAGE_EXTENSIONS:
                raise ValueError("El formato de imagen seleccionado no es compatible.")

            credential = resolve_character_credential_path(folder)
            if credential is None or not _is_plain_file(credential):
                raise ValueError("No se encontró una credencial JSON válida para el personaje.")
            credential = credential.resolve(strict=True)

            payload = json.loads(credential.read_text(encoding="utf-8"))
            if (
                not isinstance(payload, dict)
                or not isinstance(payload.get("character_data"), dict)
            ):
                raise ValueError("El archivo de credencial no contiene character_data.")

            previous_icon_path = str(
                payload["character_data"].get(self.icon_field) or ""
            )
            source_stat = source.stat()
            if source_stat.st_size <= 0 or source_stat.st_size > MAX_ICON_BYTES:
                raise ValueError(
                    "El icono debe tener contenido y no superar los 25 MiB "
                    "para poder respaldarse en Structure."
                )
            if self.require_valid_image:
                image_file = QFile(str(source))
                if not image_file.open(QIODevice.OpenModeFlag.ReadOnly):
                    raise ValueError(
                        "No se pudo abrir la imagen activa para validarla: "
                        f"{image_file.errorString()}"
                    )

                reader = None
                decoded_image = None
                try:
                    reader = QImageReader(image_file)
                    reader.setAutoTransform(True)
                    image_size = reader.size()
                    if image_size.isValid():
                        reader.setScaledSize(
                            image_size.scaled(
                                QSize(32, 32),
                                Qt.AspectRatioMode.KeepAspectRatio,
                            )
                        )
                    decoded_image = reader.read()
                finally:
                    # QImageReader can retain its QIODevice after read().
                    # Detach it and close QFile before attempting to rename
                    # the same file on Windows, otherwise the worker locks
                    # its own source and shutil.move raises WinError 32.
                    if reader is not None:
                        reader.setDevice(None)
                    image_file.close()

                if decoded_image is None or decoded_image.isNull():
                    raise ValueError(
                        "El archivo activo tiene una extensión de imagen, "
                        "pero su contenido no es una imagen válida."
                    )

            try:
                internal_relative_path = source.relative_to(folder)
                source_is_internal = True
            except ValueError:
                internal_relative_path = None
                source_is_internal = False

            if source_is_internal:
                # The selected image is already inside the character tree.
                # Keep its path and bytes unchanged, including nested folders.
                destination = source
                new_icon_path = internal_relative_path.as_posix()
            else:
                destination = self._destination_for(source, folder)
                destination = _move_with_sharing_retry(source, destination)
                moved = True

                # Persist only a path derived from the file that was actually
                # moved and verified inside the canonical character folder.
                destination = destination.resolve(strict=True)
                if not destination.is_file():
                    raise FileNotFoundError(
                        "La imagen no aparece en la carpeta del personaje "
                        "después del movimiento."
                    )
                try:
                    relative_destination = destination.relative_to(folder)
                except ValueError as error:
                    raise ValueError(
                        "La imagen movida quedó fuera de la carpeta del personaje."
                    ) from error

                os.utime(destination, (source_stat.st_atime, source_stat.st_mtime))
                new_icon_path = relative_destination.as_posix()

            payload["character_data"][self.icon_field] = new_icon_path
            _atomic_write_json(credential, payload)

            year_dir = folder.parent.parent
            year = int(year_dir.name) if year_dir.name.isdigit() else 0
            metadata = {
                "atime": source_stat.st_atime,
                "mtime": source_stat.st_mtime,
                "ctime": getattr(source_stat, "st_birthtime", source_stat.st_ctime),
                "character_icon_change": {
                    "credential_path": str(credential),
                    "icon_field": self.icon_field,
                    "old_icon_path": previous_icon_path,
                    "new_icon_path": new_icon_path,
                    "file_moved": moved,
                    "folder_name": folder.name,
                    "decision_id": self.decision_id,
                    "display_base": str(self.display_base),
                    "year": year,
                },
            }
            self.completed.emit({
                "source": str(source),
                "destination": str(destination),
                "credential_path": str(credential),
                "icon_field": self.icon_field,
                "old_icon_path": previous_icon_path,
                "new_icon_path": new_icon_path,
                "file_moved": moved,
                "folder_name": folder.name,
                "decision_id": self.decision_id,
                "display_base": str(self.display_base),
                "year": year,
                "metadata": metadata,
                "file_moved": moved,
            })
        except Exception as error:
            failure_message = str(error)
            if moved and destination is not None and destination.exists() and not source.exists():
                try:
                    _move_with_sharing_retry(destination, source)
                    moved = False
                except OSError as rollback_error:
                    failure_message = (
                        f"{error} La imagen quedó en {destination} porque "
                        "Windows no permitió revertir el movimiento: "
                        f"{rollback_error}"
                    )
            self.failed.emit(failure_message)


class CharacterIconPathUndoWorker(QThread):
    """Restore a previous icon_path when the selected image was already internal."""

    completed = pyqtSignal(bool, str)

    def __init__(
        self,
        credential_path: str | Path,
        icon_path: str,
        parent=None,
        icon_field: str = "icon_path",
    ):
        super().__init__(parent)
        self.credential_path = str(credential_path)
        self.icon_path = str(icon_path or "")
        self.icon_field = str(icon_field or "icon_path").strip()
        if self.icon_field not in {"icon_path", "icon_snd_path"}:
            raise ValueError(f"Campo de icono no permitido: {self.icon_field}")

    def run(self) -> None:
        try:
            restore_character_icon_path(
                self.credential_path,
                self.icon_path,
                self.icon_field,
            )
            self.completed.emit(True, "")
        except Exception as error:
            self.completed.emit(False, str(error))

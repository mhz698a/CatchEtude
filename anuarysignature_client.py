"""Queued local IPC notifications to AnuarySignature."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QLocalSocket

import config


SERVER_NAME = "AnuarySignatureCharacterServer"
PENDING_FILENAME = "anuarysignature_pending_icon_updates.json"


class AnuarySignatureSyncClient(QObject):
    """Persist notifications while AnuarySignature is closed and retry later."""

    status_changed = pyqtSignal(str)
    response_received = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pending_path = Path(config.APPDATA_DIR) / PENDING_FILENAME
        self._queue = self._load_queue()
        self._socket: QLocalSocket | None = None
        self._current_request: dict | None = None
        self._buffer = bytearray()
        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(20000)
        self._retry_timer.timeout.connect(self._send_next)
        if self._queue:
            self._retry_timer.start()
            QTimer.singleShot(1200, self._send_next)

    def _load_queue(self) -> list[dict]:
        try:
            payload = json.loads(self.pending_path.read_text(encoding="utf-8"))
            if isinstance(payload, list):
                return [item for item in payload if isinstance(item, dict)]
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            logging.exception("Could not load pending AnuarySignature icon updates")
        return []

    def _save_queue(self) -> None:
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=".anuarysignature-pending.",
                suffix=".tmp",
                dir=self.pending_path.parent,
                delete=False,
            ) as stream:
                temporary = Path(stream.name)
                json.dump(self._queue, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temporary, self.pending_path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink(missing_ok=True)

    def notify_character(
        self,
        credential_path: str,
        icon_path: str,
        folder_name: str,
        year: int,
        icon_field: str = "icon_path",
    ) -> str:
        """Queue a refresh for one supported character icon field."""
        icon_field = str(icon_field or "icon_path").strip()
        if icon_field not in {"icon_path", "icon_snd_path"}:
            raise ValueError(f"Campo de icono no permitido: {icon_field}")
        icon_value = str(icon_path or "")
        operation_id = uuid.uuid4().hex
        request = {
            "cmd": "refresh_character",
            "operation_id": operation_id,
            "credential_path": str(credential_path),
            "icon_field": icon_field,
            "icon_value": icon_value,
            "folder_name": str(folder_name),
            "year": int(year),
        }
        if icon_field == "icon_path":
            request["icon_path"] = icon_value
        self._queue.append(request)
        self._save_queue()
        if not self._retry_timer.isActive():
            self._retry_timer.start()
        self.status_changed.emit(
            "Cambio de icono guardado. Esperando confirmación de AnuarySignature…"
        )
        self._send_next()
        return operation_id

    def _send_next(self) -> None:
        if self._socket is not None or not self._queue:
            if not self._queue:
                self._retry_timer.stop()
            return

        self._current_request = dict(self._queue[0])
        self._buffer.clear()
        socket = QLocalSocket(self)
        self._socket = socket
        socket.connected.connect(self._on_connected)
        socket.readyRead.connect(self._on_ready_read)
        socket.errorOccurred.connect(self._on_socket_error)
        socket.connectToServer(SERVER_NAME)

    def _on_connected(self) -> None:
        socket = self._socket
        if socket is None or self._current_request is None:
            return
        payload = (
            json.dumps(self._current_request, ensure_ascii=False) + "\n"
        ).encode("utf-8")
        socket.write(payload)
        socket.flush()

    def _on_ready_read(self) -> None:
        socket = self._socket
        if socket is None:
            return
        self._buffer.extend(socket.readAll().data())
        if b"\n" not in self._buffer:
            return
        line = bytes(self._buffer).split(b"\n", 1)[0].strip()
        try:
            response = json.loads(line.decode("utf-8"))
            if not isinstance(response, dict):
                raise ValueError("Response root must be an object")
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            response = {
                "ok": False,
                "retryable": True,
                "message": "AnuarySignature respondió con un mensaje inválido.",
            }

        if response.get("ok") or not response.get("retryable", False):
            if self._queue:
                self._queue.pop(0)
                self._save_queue()
        self.response_received.emit(response)
        if response.get("ok"):
            warnings = [str(item) for item in (response.get("warnings") or [])]
            message = (
                "AnuarySignature confirmó la actualización y el respaldo en Structure."
            )
            if warnings:
                message += " Otras observaciones: " + "; ".join(warnings)
            self.status_changed.emit(message)
        elif response.get("retryable", False):
            self.status_changed.emit(
                "AnuarySignature recibió la actualización, pero el respaldo queda pendiente."
            )
        else:
            self.status_changed.emit(
                "AnuarySignature rechazó la actualización: "
                + str(response.get("message") or response.get("error") or "error")
            )
        self._finish_socket(process_next=bool(response.get("ok")))

    def _on_socket_error(self, _error) -> None:
        if self._socket is None:
            return
        self.status_changed.emit(
            "AnuarySignature no está disponible. La actualización quedó guardada "
            "en la cola local y se reintentará automáticamente."
        )
        self._finish_socket()

    def _finish_socket(self, process_next: bool = False) -> None:
        socket = self._socket
        self._socket = None
        self._current_request = None
        self._buffer.clear()
        if socket is not None:
            socket.abort()
            socket.deleteLater()
        if self._queue:
            self._retry_timer.start()
            if process_next:
                QTimer.singleShot(150, self._send_next)
        else:
            self._retry_timer.stop()

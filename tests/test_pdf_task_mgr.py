"""Tests for native PDF and file-conversion task dispatch."""

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtWidgets

_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import pdf_task_mgr


class TestPDFTaskManager(unittest.TestCase):
    def test_native_task_catalog_contains_all_legacy_operations(self):
        self.assertEqual(
            set(pdf_task_mgr.PDF_TASK_DEFINITIONS),
            {
                "imgs_to_pdf",
                "pdf_to_jpeg",
                "extract_images",
                "merge_pdfs",
                "images_to_ico",
                "images_to_png",
                "images_to_jpg",
                "svg_to_png",
                "svg_to_ico",
                "audio_to_mp3",
                "word_to_pdf",
            },
        )

    def test_tray_picker_dispatches_selected_files_to_native_worker(self):
        selected = ["/tmp/first.pdf", "/tmp/second.pdf"]
        with (
            patch(
                "PyQt6.QtWidgets.QFileDialog.getOpenFileNames",
                return_value=(selected, ""),
            ) as picker,
            patch.object(pdf_task_mgr, "run_pdf_task", return_value="started") as run_task,
        ):
            result = pdf_task_mgr.run_pdf_task_from_dialog(None, "merge_pdfs")

        self.assertEqual(result, "started")
        picker.assert_called_once()
        run_task.assert_called_once_with(
            None,
            "merge_pdfs",
            [Path(path) for path in selected],
            "Unir PDFs",
        )

    def test_worker_imports_conversion_engine_only_when_task_runs(self):
        output = {}
        fake_engine = types.ModuleType("file_conversion_mgr")

        def convert(task_type, files, output_dir, **kwargs):
            output["task_type"] = task_type
            output["files"] = files
            result = Path(output_dir) / "converted.png"
            result.write_bytes(b"converted")
            return [result], []

        fake_engine.run_file_conversion = convert
        worker = pdf_task_mgr.PDFWorkerThread("images_to_png", [Path("source.png")])
        completed = []
        worker.finished_success.connect(lambda files, warnings: completed.append((files, warnings)))

        with tempfile.TemporaryDirectory() as downloads:
            with patch.object(pdf_task_mgr.config, "DOWNLOADS", Path(downloads)):
                with patch.dict(sys.modules, {"file_conversion_mgr": fake_engine}):
                    worker.run()

                self.assertEqual(output["task_type"], "images_to_png")
                self.assertEqual(output["files"], [Path("source.png")])
                self.assertEqual(len(completed), 1)
                self.assertEqual(completed[0][1], [])
                output_path = Path(downloads) / "converted.png"
                self.assertEqual(completed[0][0], [output_path])
                self.assertEqual(output_path.read_bytes(), b"converted")
        worker.cleanup_temp()


if __name__ == "__main__":
    unittest.main()

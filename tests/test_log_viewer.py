import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PyQt6 import QtWidgets

from log_viewer import LogViewerWindow, MAX_PENDING_LOGS


class TestLogViewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def tearDown(self):
        for widget in self.app.topLevelWidgets():
            if isinstance(widget, LogViewerWindow):
                widget.close()
        self.app.processEvents()

    def test_log_records_are_buffered_and_flushed_in_batches(self):
        viewer = LogViewerWindow()
        viewer.enqueue_log("INFO", "first message")
        viewer.enqueue_log("INFO", "second message")
        viewer.enqueue_log("CHARS", "character activity")

        self.assertEqual(viewer.txt_info.toPlainText(), "")
        viewer.flush_pending_logs()

        self.assertEqual(
            viewer.txt_info.toPlainText().splitlines(),
            ["first message", "second message"],
        )
        self.assertEqual(viewer.txt_chars.toPlainText(), "character activity")
        self.assertFalse(viewer._pending_logs)

    def test_error_batch_selects_and_opens_the_error_view(self):
        viewer = LogViewerWindow()
        viewer.enqueue_log("ERROR", "worker failed")
        viewer.flush_pending_logs()

        self.assertTrue(viewer.isVisible())
        self.assertIs(viewer.tabs.currentWidget(), viewer.txt_error)
        self.assertEqual(viewer.txt_error.toPlainText(), "worker failed")

    def test_pending_queue_is_bounded(self):
        viewer = LogViewerWindow()
        for index in range(MAX_PENDING_LOGS + 10):
            viewer.enqueue_log("INFO", f"message-{index}")
        self.assertEqual(len(viewer._pending_logs), MAX_PENDING_LOGS)
        self.assertEqual(viewer._pending_logs[0][1], "message-10")

    def test_thread_table_reports_only_local_threads_and_labels_stack_correctly(self):
        viewer = LogViewerWindow()
        fake_thread = SimpleNamespace(name="Worker-1", ident=1234)
        with patch("log_viewer.threading.enumerate", return_value=[fake_thread]), patch(
            "log_viewer.threading.stack_size", return_value=2 * 1024 * 1024
        ), patch(
            "log_viewer.get_thread_log_snapshot",
            return_value={"Worker-1": "last task completed"},
        ):
            viewer._refresh_threads()

        self.assertEqual(viewer.thread_table.rowCount(), 1)
        self.assertEqual(viewer.thread_table.item(0, 0).text(), "CatchEtude")
        self.assertEqual(viewer.thread_table.item(0, 1).text(), "1234")
        self.assertEqual(viewer.thread_table.item(0, 3).text(), "2.00 MB")
        self.assertEqual(viewer.thread_table.item(0, 4).text(), "last task completed")
        headers = [
            viewer.thread_table.horizontalHeaderItem(i).text()
            for i in range(viewer.thread_table.columnCount())
        ]
        self.assertIn("Pila configurada", headers)


if __name__ == "__main__":
    unittest.main()

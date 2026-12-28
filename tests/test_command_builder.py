"""Regression tests for Command Builder defaults, playlist detection and execution."""

import os
import subprocess
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from cmd_builder import CommandBuilderApp


class TestCommandBuilderApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = CommandBuilderApp()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_output_template_does_not_include_video_id(self):
        self.assertEqual(
            self.window.yt_output_template.text(),
            "%(title)s.%(ext)s",
        )
        self.assertNotIn("%(id)s", self.window.cmd_output.toPlainText())

    def test_metadata_and_thumbnail_options_are_independent(self):
        self.assertTrue(self.window.yt_metadata.isChecked())
        self.assertTrue(self.window.yt_thumbnail.isChecked())

        command = self.window.cmd_output.toPlainText()
        self.assertIn("--embed-metadata", command)
        self.assertIn("--embed-thumbnail", command)

        self.window.yt_thumbnail.setChecked(False)
        command = self.window.cmd_output.toPlainText()
        self.assertIn("--embed-metadata", command)
        self.assertNotIn("--embed-thumbnail", command)

        self.window.yt_metadata.setChecked(False)
        command = self.window.cmd_output.toPlainText()
        self.assertNotIn("--embed-metadata", command)
        self.assertNotIn("--embed-thumbnail", command)

        self.assertTrue(self.window.gdl_write_metadata.isChecked())
        self.window.tabs.setCurrentWidget(self.window.tab_gallerydl)
        self.assertIn("--write-metadata", self.window.cmd_output.toPlainText())

    def test_force_mp4_is_added_for_video_and_disabled_for_audio(self):
        self.assertTrue(self.window.yt_force_mp4.isEnabled())
        self.window.yt_force_mp4.setChecked(True)
        self.assertIn("--recode-video mp4", self.window.cmd_output.toPlainText())

        self.window.yt_format.setCurrentIndex(1)
        self.assertFalse(self.window.yt_force_mp4.isEnabled())
        self.assertFalse(self.window.yt_force_mp4.isChecked())
        self.assertNotIn("--recode-video", self.window.cmd_output.toPlainText())

        self.window.yt_format.setCurrentIndex(2)
        self.assertFalse(self.window.yt_force_mp4.isEnabled())
        self.window.yt_format.setCurrentIndex(4)
        self.assertTrue(self.window.yt_force_mp4.isEnabled())

    def test_custom_audio_only_format_disables_force_mp4(self):
        self.window.yt_format.setCurrentIndex(6)
        self.window.yt_custom_format.setText("bestaudio")
        self.assertFalse(self.window.yt_force_mp4.isEnabled())
        self.assertNotIn("--recode-video", self.window.cmd_output.toPlainText())

    def test_playlist_url_checks_and_enables_playlist_numbering(self):
        self.window.yt_url.setText(
            "https://www.youtube.com/watch?v=video123&list=PL_example"
        )

        self.assertTrue(self.window.yt_playlist_num.isEnabled())
        self.assertTrue(self.window.yt_playlist_num.isChecked())
        self.assertIn("%(playlist_index)s", self.window.cmd_output.toPlainText())

    def test_regular_video_url_disables_and_unchecks_playlist_numbering(self):
        self.window.yt_url.setText("https://www.youtube.com/watch?v=video123")

        self.assertFalse(self.window.yt_playlist_num.isEnabled())
        self.assertFalse(self.window.yt_playlist_num.isChecked())
        self.assertNotIn("%(playlist_index)s", self.window.cmd_output.toPlainText())

    def test_playlist_checkbox_can_be_disabled_for_a_playlist(self):
        self.window.yt_url.setText(
            "https://www.youtube.com/playlist?list=PL_example"
        )
        self.window.yt_playlist_num.setChecked(False)
        self.window.yt_dir.setText("C:/Downloads/Updated")

        self.assertTrue(self.window.yt_playlist_num.isEnabled())
        self.assertFalse(self.window.yt_playlist_num.isChecked())
        self.assertNotIn("%(playlist_index)s", self.window.cmd_output.toPlainText())

    def test_execute_download_uses_a_persistent_new_command_window(self):
        self.window.yt_url.setText("https://www.youtube.com/watch?v=video123")
        generated_command = self.window.cmd_output.toPlainText()

        with patch("cmd_builder.subprocess.Popen") as popen:
            self.window.execute_download()

        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], f"cmd.exe /k {generated_command}")
        self.assertEqual(
            kwargs["creationflags"],
            getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010),
        )

    def test_execute_download_rejects_the_url_placeholder(self):
        with (
            patch("cmd_builder.subprocess.Popen") as popen,
            patch("cmd_builder.QMessageBox.warning") as warning,
        ):
            self.window.execute_download()

        popen.assert_not_called()
        warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()

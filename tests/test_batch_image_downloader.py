"""Regression tests for gallery-dl batch URL and command construction."""

import unittest
from pathlib import Path

from batch_image_downloader import (
    build_gallery_dl_arguments,
    format_command,
    parse_batch_urls,
)


class TestBatchImageDownloaderArguments(unittest.TestCase):
    def test_parse_urls_trims_blank_lines_and_preserves_order(self):
        urls = parse_batch_urls(
            "\n https://zerochan.net/a \n\nhttps://example.com/gallery/b\n"
        )
        self.assertEqual(
            urls,
            [
                "https://zerochan.net/a",
                "https://example.com/gallery/b",
            ],
        )

    def test_parse_urls_rejects_invalid_lines(self):
        with self.assertRaisesRegex(ValueError, "invalid:"):
            parse_batch_urls(
                "https://example.com/ok\nnot-a-url\nftp://example.com/file"
            )

    def test_parse_urls_rejects_empty_input(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            parse_batch_urls("\n  \n")

    def test_parse_urls_rejects_malformed_authority(self):
        with self.assertRaisesRegex(ValueError, "invalid:"):
            parse_batch_urls("https://[invalid")

    def test_gallery_dl_arguments_include_configured_options(self):
        urls_file = Path("C:/Temp/urls.txt")
        arguments = build_gallery_dl_arguments(
            urls_file,
            Path("C:/Downloads/Images"),
            range_value="1-20",
            username="user",
            password="secret",
            browser="chrome",
            write_metadata=True,
            write_tags=True,
            unzip=True,
            sleep_seconds=3,
            extra_arguments="--retries 5 --filter \"rating == 'g'\"",
        )
        self.assertEqual(arguments[:3], [
            "gallery-dl", "-i", str(urls_file)
        ])
        self.assertIn("--range", arguments)
        self.assertIn("1-20", arguments)
        self.assertIn("--cookies-from-browser", arguments)
        self.assertIn("chrome", arguments)
        self.assertIn("--write-metadata", arguments)
        self.assertIn("--write-tags", arguments)
        self.assertIn("--unzip", arguments)
        self.assertEqual(arguments[-1], "rating == 'g'")
        self.assertEqual(arguments[arguments.index("--sleep") + 1], "3")

    def test_command_preview_masks_password(self):
        arguments = [
            "gallery-dl", "-u", "user", "-p", "private-value",
            "-i", "C:/Temp/urls.txt",
        ]
        rendered = format_command(arguments)
        self.assertIn("********", rendered)
        self.assertNotIn("private-value", rendered)


if __name__ == "__main__":
    unittest.main()

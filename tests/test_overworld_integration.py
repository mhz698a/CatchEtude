"""Regression tests for the in-process Overworld migration."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestOverworldIntegration(unittest.TestCase):
    def test_legacy_overworld_service_and_ipc_modules_are_retired(self):
        for filename in (
            "overworld_service.pyw",
            "overworld_ipc_mgr.py",
            "overworld_scanner_mgr.py",
        ):
            with self.subTest(filename=filename):
                self.assertFalse((ROOT / filename).exists())

    def test_selection_panel_no_longer_uses_overworld_ipc(self):
        source = (ROOT / "selection_panel_mgr.py").read_text(encoding="utf-8")
        self.assertNotIn("OverworldServiceClient", source)
        self.assertNotIn("overworld_ipc_mgr", source)
        self.assertIn(
            'overworld_year = year if secondary == "overworld_metadata" else None',
            source,
        )

    def test_service_manager_only_retains_overworld_startup_cleanup(self):
        source = (ROOT / "service_mgr.py").read_text(encoding="utf-8")
        self.assertNotIn("def start_overworld_service", source)
        self.assertIn("LEGACY_OVERWORLD_SERVER_NAME", source)
        self.assertIn("LEGACY_OVERWORLD_MUTEX_NAME", source)
        self.assertIn(r'overworld_service\.pyw', source)
        self.assertIn("include_legacy_overworld", source)
        self.assertNotIn("def _wait_for_server", source)

    def test_main_application_does_not_launch_overworld_helper(self):
        source = (ROOT / "catchetude.pyw").read_text(encoding="utf-8")
        self.assertNotIn("start_overworld_service", source)
        self.assertIn("start_watchdog()", source)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("overworld_cache_mgr.py", readme)


if __name__ == "__main__":
    unittest.main()

"""Regression tests for removal of the third-party plugin framework."""

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
RETIRED_FILES = [
    "plugin_api.py",
    "plugin_host.py",
    "plugin_manager.py",
    "plugin_manager_dialog.py",
    "plugin_registry.py",
    "plugin_runner.py",
    "plugin_templates/README.md",
    "plugin_templates/basic_plugin.py",
    "plugin_templates/service_plugin.pyw",
    "plugins/divition_subfolder_plugin.py",
    "plugins/fast_image_viewer_plugin.py",
    "plugins/file_conversion_mgr.pylib",
    "plugins/pdf_gui_runner.pylib",
    "plugins/pdf_tools_mgr.pylib",
    "plugins/pdf_tools_plugin.py",
    "tests/test_pdf_tools_plugin.py",
    "tests/test_plugin_host.py",
    "tests/test_plugin_manager.py",
    "tests/test_plugin_registry.py",
    "tests/test_plugin_ui.py"
]
RETIRED_MODULES = {
    "plugin_api",
    "plugin_host",
    "plugin_manager",
    "plugin_manager_dialog",
    "plugin_registry",
    "plugin_runner",
}


class TestPluginArchitectureRetired(unittest.TestCase):
    def test_framework_templates_wrappers_and_plugin_tests_are_removed(self):
        for relative_path in RETIRED_FILES:
            with self.subTest(path=relative_path):
                self.assertFalse((ROOT / relative_path).exists())
        self.assertFalse((ROOT / "plugins").exists())
        self.assertFalse((ROOT / "plugin_templates").exists())

    def test_runtime_sources_do_not_import_retired_plugin_modules(self):
        runtime_files = []
        for pattern in ("*.py", "*.pyw", "*.pylib"):
            runtime_files.extend(ROOT.rglob(pattern))
        for path in runtime_files:
            if "tests" in path.relative_to(ROOT).parts:
                continue
            with self.subTest(path=str(path.relative_to(ROOT))):
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                except (SyntaxError, UnicodeDecodeError):
                    self.fail(f"Runtime source is not valid Python: {path}")
                imported_modules = set()
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        imported_modules.update(alias.name.split(".")[0] for alias in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        imported_modules.add(node.module.split(".")[0])
                self.assertFalse(imported_modules.intersection(RETIRED_MODULES))

    def test_startup_config_no_longer_creates_plugin_directories_or_state(self):
        source = (ROOT / "config.py").read_text(encoding="utf-8")
        self.assertNotIn("PLUGINS_DIR", source)
        self.assertNotIn("PLUGIN_STATE_PATH", source)
        self.assertNotIn("PLUGIN_CONFIG_DIR", source)

    def test_runtime_log_viewer_has_no_plugin_management_or_plugin_tab(self):
        localization = (ROOT / "localization.py").read_text(encoding="utf-8")
        log_manager = (ROOT / "log_mgr.py").read_text(encoding="utf-8")
        log_viewer = (ROOT / "log_viewer.py").read_text(encoding="utf-8")
        self.assertNotIn("btn_refresh_plugins", localization)
        self.assertNotIn("plugins_dialog_title", localization)
        self.assertNotIn("PLUGINS_LEVEL", log_manager)
        self.assertNotIn("log_plugin", log_manager)
        self.assertNotIn('"PLUGINS"', log_viewer)
        self.assertNotIn("txt_plugins", log_viewer)

    def test_readme_describes_native_only_architecture_and_compatibility_migration(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("infraestructura de extensiones de terceros fue retirada", readme)
        self.assertIn("geometría antigua del visor", readme)
        self.assertNotIn("su retirada física corresponde a una etapa posterior", readme)


if __name__ == "__main__":
    unittest.main()

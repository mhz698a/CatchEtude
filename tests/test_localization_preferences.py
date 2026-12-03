import json
from unittest.mock import patch

from localization import LocalizationManager


def test_language_selection_persists_and_synchronizes_instances(tmp_path):
    language_file = tmp_path / "lang.json"
    with patch("localization.config.LANG_PATH", language_file):
        first = LocalizationManager()
        second = LocalizationManager()

        assert first.current_lang() == "es"
        assert second.current_lang() == "es"

        assert first.set_lang("en", persist=True) is True
        assert first.current_lang() == "en"
        assert second.current_lang() == "en"
        assert json.loads(language_file.read_text(encoding="utf-8")) == {
            "lang": "en"
        }

        language_file.write_text('{"lang":"es"}', encoding="utf-8")
        assert second.reload_lang() == "es"
        assert first.current_lang() == "es"

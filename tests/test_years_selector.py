"""Tests for the chronological year selector."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtWidgets

import config
from years_selector import YearsTableWidget


class TestYearsTableWidget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.widget = YearsTableWidget(config.YEARS)
        self.widget.resize(100, 600)
        self.widget.show()
        self.app.processEvents()

    def tearDown(self):
        self.widget.close()
        self.widget.deleteLater()
        self.app.processEvents()

    def test_config_years_include_1999_through_2003_in_order(self):
        self.assertEqual(config.YEARS[:5], [1999, 2000, 2001, 2002, 2003])
        self.assertEqual(config.YEARS, sorted(config.YEARS))
        self.assertEqual(len(config.YEARS), len(set(config.YEARS)))

    def test_all_years_are_visible_in_chronological_order(self):
        visible_years = [
            int(item.text())
            for row in range(self.widget.rowCount())
            for column in range(self.widget.columnCount())
            if (item := self.widget.item(row, column)) is not None
        ]

        self.assertEqual(visible_years, config.YEARS)
        for year in range(1999, 2004):
            self.assertIn(year, visible_years)

    def test_legacy_years_are_selectable_directly_from_the_table(self):
        for year in range(1999, 2004):
            target = next(
                self.widget.item(row, column)
                for row in range(self.widget.rowCount())
                for column in range(self.widget.columnCount())
                if self.widget.item(row, column)
                and int(self.widget.item(row, column).text()) == year
            )
            emitted = []

            def capture_year(changed_year):
                emitted.append(changed_year)

            self.widget.yearChanged.connect(capture_year)
            self.widget.setCurrentItem(target)

            self.assertEqual(self.widget.current_year(), year)
            self.assertIn(year, emitted)
            self.widget.yearChanged.disconnect(capture_year)

    def test_hidden_year_menu_and_state_are_removed(self):
        self.assertFalse(hasattr(self.widget, "_hidden_years"))
        self.assertFalse(hasattr(self.widget, "_current_hidden_year"))
        self.assertFalse(hasattr(self.widget, "_select_hidden_year"))
        self.assertNotIn("contextMenuEvent", type(self.widget).__dict__)


if __name__ == "__main__":
    unittest.main()

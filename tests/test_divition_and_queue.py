import unittest
import sys
from pathlib import Path
import tempfile
import shutil

# Mock ctypes windll and WinDLL for Linux/CI environment
import ctypes
if not hasattr(ctypes, 'windll'):
    class MockWinDLL:
        def __getattr__(self, name):
            class MockDLL:
                def __getattr__(self, func):
                    return lambda *args, **kwargs: 1
            return MockDLL()
    ctypes.windll = MockWinDLL()
    ctypes.WinDLL = lambda name: MockWinDLL()
if not hasattr(ctypes, 'WINFUNCTYPE'):
    ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE

# Dynamic mocking of Windows-specific modules for headless Linux environments
try:
    import win32file
except ImportError:
    sys.modules['win32file'] = type('MockWin32File', (), {})
    sys.modules['win32con'] = type('MockWin32Con', (), {})
    sys.modules['win32event'] = type('MockWin32Event', (), {})
    sys.modules['win32api'] = type('MockWin32Api', (), {})
    sys.modules['win32process'] = type('MockWin32Process', (), {})
    sys.modules['pywintypes'] = type('MockPyWinTypes', (), {
        'error': Exception
    })

try:
    import send2trash
except ImportError:
    sys.modules['send2trash'] = type('MockSend2Trash', (), {
        'send2trash': lambda x: True
    })

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6 import QtWidgets
from state_manager import StateManager, State
from divition_subfolder import SplitFolderWorker, SplitFolderDialog
from selection_panel_mgr import SelectionPanel
from queue_panel_mgr import QueuePanel

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


class TestQueueAndDivisionFeatures(unittest.TestCase):

    def test_selection_panel_is_independent_of_plugin_manager(self):
        panel = SelectionPanel()
        self.assertFalse(hasattr(panel, "plugin_mgr"))

    def test_action_panel_does_not_add_file_actions_for_folders(self):
        from action_panel_mgr import ActionPanel

        action_panel = ActionPanel()
        with tempfile.TemporaryDirectory() as tmpdir:
            folder_path = Path(tmpdir) / "TestDirectory"
            folder_path.mkdir()
            action_panel.set_file(folder_path, hide_secure=False)
            native_actions = [
                action for action in action_panel.action_toolbar.actions()
                if action.property("catchEtudeFeatureAction")
            ]
            self.assertEqual(native_actions, [])
        action_panel.close()

    def test_queue_context_menu_action_states(self):
        panel = QueuePanel()
        panel.resize(380, 600)
        panel.show()
        app.processEvents()

        def get_action_states(row):
            item = panel.queue_list_widget.item(row)
            position = panel.queue_list_widget.visualItemRect(item).center()
            captured = {}

            def capture_menu(menu, *_args):
                actions = [
                    action for action in menu.actions()
                    if not action.isSeparator()
                ]
                self.assertEqual(len(actions), 4)
                captured["rename"] = actions[0].isEnabled()
                captured["activate"] = actions[1].isEnabled()
                captured["send_top"] = actions[2].isEnabled()
                captured["send_bottom"] = actions[3].isEnabled()
                return None

            # Keep the real QAction instances but avoid opening a blocking menu
            # in the offscreen CI environment.
            with patch.object(QtWidgets.QMenu, "exec", new=capture_menu):
                panel._on_queue_context_menu(position)

            return captured

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                paths = [Path(tmpdir) / f"file_{index}.txt" for index in range(3)]
                for path in paths:
                    path.write_text("queue item", encoding="utf-8")

                f1, f2, f3 = paths

                # A single active item cannot be moved in either direction.
                panel.update_queue([f1], str(f1))
                self.assertEqual(panel.queue_list_widget.count(), 1)
                single = get_action_states(0)
                self.assertTrue(single["rename"])
                self.assertFalse(single["activate"])
                self.assertFalse(single["send_top"])
                self.assertFalse(single["send_bottom"])

                # In a three-item queue, movement availability depends on row.
                panel.update_queue([f1, f2, f3], str(f1))
                self.assertEqual(panel.queue_list_widget.count(), 3)

                first = get_action_states(0)
                self.assertFalse(first["activate"])
                self.assertFalse(first["send_top"])
                self.assertTrue(first["send_bottom"])

                middle = get_action_states(1)
                self.assertTrue(middle["activate"])
                self.assertTrue(middle["send_top"])
                self.assertTrue(middle["send_bottom"])

                last = get_action_states(2)
                self.assertTrue(last["activate"])
                self.assertTrue(last["send_top"])
                self.assertFalse(last["send_bottom"])
        finally:
            panel.close()
            panel.deleteLater()
            app.processEvents()

    def test_queue_multiselection_keeps_first_selected_and_survives_refresh(self):
        panel = QueuePanel()
        f1 = Path("/tmp/f1.txt")
        f2 = Path("/tmp/f2.txt")
        f3 = Path("/tmp/f3.txt")

        panel.update_queue([f1, f2, f3], str(f1))
        self.assertEqual(
            panel.queue_list_widget.selectionMode(),
            QtWidgets.QAbstractItemView.SelectionMode.MultiSelection,
        )
        self.assertTrue(panel.queue_list_widget.item(0).isSelected())

        panel.queue_list_widget.item(1).setSelected(True)
        panel.queue_list_widget.item(0).setSelected(False)
        self.assertTrue(panel.queue_list_widget.item(0).isSelected())
        self.assertTrue(panel.queue_list_widget.item(1).isSelected())

        # Queue refreshes must not erase the user's pending selections.
        panel.update_queue([f1, f2, f3], str(f1))
        self.assertEqual(panel.get_selected_paths(), [f1, f2])
        self.assertTrue(panel.queue_list_widget.item(0).isSelected())

    def test_undo_queue_refresh_selects_new_active_and_deselects_previous_active(self):
        panel = QueuePanel()
        f1 = Path("/tmp/first.txt")
        f2 = Path("/tmp/second.txt")
        f3 = Path("/tmp/third.txt")
        undo_1 = Path("/tmp/undo_1.txt")
        undo_2 = Path("/tmp/undo_2.txt")

        panel.update_queue([f1, f2, f3], str(f1))
        panel.queue_list_widget.item(1).setSelected(True)

        # First Undo puts a restored file at the head of the queue.
        panel.update_queue([undo_1, f1, f2, f3], str(undo_1))
        self.assertEqual(panel.get_selected_paths(), [undo_1, f2])
        self.assertFalse(panel.queue_list_widget.item(1).isSelected())

        # A second Undo selects the newly restored active file, not the prior head.
        panel.update_queue([undo_2, undo_1, f1, f2, f3], str(undo_2))
        self.assertEqual(panel.get_selected_paths(), [undo_2, f2])
        self.assertFalse(panel.queue_list_widget.item(1).isSelected())

    def test_queue_reordering(self):
        sm = StateManager()

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            f1 = tmp / "file1.txt"
            f2 = tmp / "file2.txt"
            f3 = tmp / "file3.txt"
            f4 = tmp / "file4.txt"
            for f in (f1, f2, f3, f4):
                f.write_text("content")

            sm.enqueue_files([f1, f2, f3, f4])
            sm._state = State.USER_DECIDING
            sm._active_file = f1
            sm._queue_list = [f1, f2, f3, f4]

            # Current queue list: [f1, f2, f3, f4]
            self.assertEqual(sm._queue_list, [f1, f2, f3, f4])

            # Send f4 to top (should be placed right after active f1)
            res = sm.move_queued_file_to_top(f4)
            self.assertTrue(res)
            self.assertEqual(sm._queue_list, [f1, f4, f2, f3])

            # Send f4 to bottom (f4 is not active)
            res = sm.move_queued_file_to_bottom(f4)
            self.assertTrue(res)
            self.assertEqual(sm._queue_list, [f1, f2, f3, f4])

            # Send active file f1 to bottom -> f2 becomes active, f1 moves to end
            res = sm.move_queued_file_to_bottom(f1)
            self.assertTrue(res)
            self.assertEqual(sm._active_file, f2)
            self.assertEqual(sm._queue_list, [f2, f3, f4, f1])

    def test_split_folder_dialog_calc(self):
        # < 100 files -> min 2, max 4
        dlg_small = SplitFolderDialog(total_files=80)
        self.assertEqual(dlg_small.min_parts, 2)
        self.assertEqual(dlg_small.max_parts, 4)

        # >= 100 files -> min 2, max total_files // 50
        dlg_large = SplitFolderDialog(total_files=250)
        self.assertEqual(dlg_large.min_parts, 2)
        self.assertEqual(dlg_large.max_parts, 5)

    def test_split_folder_worker(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = Path(tmpdir) / "SerieA"
            target_dir.mkdir()

            # Create 10 dummy files
            for i in range(10):
                (target_dir / f"file_{i:02d}.txt").write_text("hello")

            worker = SplitFolderWorker(target_dir, parts_count=3)

            results = []
            worker.finished_signal.connect(lambda ok, msg: results.append((ok, msg)))
            worker.do_work()

            self.assertEqual(len(results), 1)
            self.assertTrue(results[0][0])

            # Check subfolders
            part0 = Path(tmpdir) / "SerieA_000"
            part1 = Path(tmpdir) / "SerieA_001"
            part2 = Path(tmpdir) / "SerieA_002"

            self.assertTrue(part0.exists())
            self.assertTrue(part1.exists())
            self.assertTrue(part2.exists())

            # 10 files split across 3 parts -> 4, 3, 3 files
            self.assertEqual(len(list(part0.iterdir())), 4)
            self.assertEqual(len(list(part1.iterdir())), 3)
            self.assertEqual(len(list(part2.iterdir())), 3)

            # Original folder remains empty
            self.assertEqual(len(list(target_dir.iterdir())), 0)


if __name__ == "__main__":
    unittest.main()

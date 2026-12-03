            )
            return

        reply = QtWidgets.QMessageBox.question(
            self, self.loc.get("msg_exit_title"), self.loc.get("msg_exit_confirm"),
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No
        )
        if reply == QtWidgets.QMessageBox.StandardButton.Yes:
            self._real_close = True
            QApplication.quit()

    def closeEvent(self, event):
        if not self._real_close:
            event.ignore()
            self._manual_hide()
            return

        if self._flatten_operation is not None or not self.background_move_mgr.is_idle():
            logging.warning("Close event blocked: active background file moves are in progress.")
            QtWidgets.QMessageBox.warning(
                self,
                self.loc.get("msg_cannot_close_moving_title") or "Operación en progreso",
                self.loc.get("msg_cannot_close_moving") or "No se puede cerrar la aplicación mientras se realiza un movimiento de archivos. Por favor, espere a que termine."
            )
            self._real_close = False
            event.ignore()
        else:
            self._closing = True
            self.background_move_mgr.stop_accepting_new_moves()
            self.background_move_mgr.wait_for_done(30000)
            self.background_move_mgr.move_started.disconnect(self._on_background_move_started)
            self.background_move_mgr.move_progress.disconnect(self._on_background_move_progress)
            self.background_move_mgr.move_finished.disconnect(self._on_background_move_finished)
            if hasattr(self, "selection_panel") and self.selection_panel is not None:
                self.selection_panel.shutdown_character_icon_scanning()
            event.accept()

    def _manual_hide(self):
        self.hide()
        if self.state_manager.has_pending_work():
            self._pending_dialog.set_pending_count(self.state_manager.pending_count())
            self._pending_dialog.show()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_tray_show_hide_action()
        if hasattr(self, "selection_panel") and self.selection_panel:
            self.selection_panel.set_subfolders_enabled(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self._update_tray_show_hide_action()

    def _toggle_show_hide(self):
        if self.isVisible():
            self._manual_hide()
        else:
            self._bring_and_center()

    def _update_tray_show_hide_action(self):
        if hasattr(self, 'tray_mgr'):
            self.tray_mgr.update_show_hide_action()
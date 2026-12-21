def _open_workshop(self):
    # An import selects the imported team, so ask before anything is downloaded.
    if not self._guard_unsaved_changes():
        return
    try:
        codes = fetch_all_workshop_teams()
    except Exception as e:
        show_info_bar(self.window(), str(e), title=self.tr("Workshop Error"), error=True)
        return
    dialog = WorkshopDialog(codes, parent=self.window())
    dialog.import_requested.connect(lambda code: self._import_workshop_code(code, dialog))
    dialog.exec()

"""Run production ZIP slots with real Qt nested loops and isolated archives."""
import ast
import base64
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from urllib.parse import urlparse

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QPushButton, QWidget
from shiboken6 import delete
from test_qt import APP, ROOT, data, jobs, ui_scope, wait_until
from test_data import zip_bytes


class ArchiveModalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.url = "https://raw.githubusercontent.com/fixture/team.zip"
        source = data.source_identity("zip", [self.url])
        data.Cache(self.tmp.name).write(source, zip_bytes())
        self.service = jobs.WorkshopJobs(APP, cache_dir=self.tmp.name)
        self.addCleanup(self.service.shutdown)
        scope = ui_scope(self.service)
        self.events = []
        self.modals = []
        self.imports = []
        self.errors = []
        self.invalid = False
        self.scenario = None
        self.after_message = None

        def request(payload, owner):
            if self.scenario:
                payload["scenario"] = self.scenario
            ticket = self.service.request(payload, owner)
            ticket.message.connect(lambda m: self.events.append(m["state"]))
            ticket.finished.connect(lambda: self.events.append("finished"))
            return ticket

        def inspect(path):
            manifest = data.validate_content(source, Path(path).read_bytes())
            if self.invalid:
                raise ValueError("invalid fixture")
            return {"manifest": manifest}

        def modal(kind):
            box = QDialog(self.tab)
            box.ok_button = QPushButton(box)
            box.cancel_button = QPushButton(box)
            original = box.exec

            def run():
                frame = sys._getframe()
                stack = []
                while frame:
                    if Path(frame.f_code.co_filename).name == "WorkshopJobs.py":
                        stack.append(frame.f_code.co_name)
                    frame = frame.f_back
                self.modals.append((kind, stack))
                QTimer.singleShot(60, box, box.reject)
                return original()

            box.exec = run
            return box

        scope.update(urlparse=urlparse, tempfile=tempfile, base64=base64,
                     WORKSHOP_ARCHIVE_HOSTS=data.ARCHIVE_HOSTS,
                     WORKSHOP_JOBS=SimpleNamespace(manager=lambda app: SimpleNamespace(request=request)),
                     inspect_team_archive=inspect, ImportTeamDialog=lambda *a: modal("preview"),
                     confirmation_dialog=lambda *a: modal("error"), import_custom_team=self.imports.append,
                     show_info_bar=lambda *a, **kw: self.errors.append("error"))
        cls = next(n for n in ast.parse((ROOT / "WorkshopTab.py").read_text(encoding="utf8")).body
                   if isinstance(n, ast.ClassDef) and n.name == "CharacterCodeTab")
        methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in (
            "_import_workshop_code", "_workshop_archive_message", "_preview_and_import_archive")]
        exec(compile(ast.Module(body=methods, type_ignores=[]), "production-archive", "exec"), scope)
        tab = type("Tab", (QWidget,), {n.name: scope[n.name] for n in methods})
        self.tab = tab()
        self.dialog = scope["WorkshopDialog"]([])
        self.tab._workshop_dialog = self.dialog

    def start(self):
        self.tab._import_workshop_code({"rawUrl": self.url}, self.dialog)
        if self.after_message:
            self.dialog._archive_ticket.message.connect(self.after_message)

    def finish(self):
        self.assertTrue(wait_until(lambda: not self.service.jobs))
        # Drain queued callbacks with a bounded event loop even for negative controls.
        done = []
        QTimer.singleShot(30, lambda: done.append(True))
        self.assertTrue(wait_until(lambda: done))

    def test_cached_exit_cancel_and_repeat(self):
        for i in (1, 2):
            self.start()
            self.finish()
            self.assertEqual(self.modals, [("preview", [])] * i)
            self.assertEqual(self.events, ["cached", "finished"] * i)
            self.assertEqual(self.imports, [])
            self.assertFalse(self.errors)

    def test_modal_error_outside_process_stack(self):
        self.invalid = True
        self.start()
        self.finish()
        self.assertEqual(self.modals, [("error", [])])

    def fake(self, scenario):
        self.service.worker = ROOT / "tests" / "fixtures" / "fake_worker.py"
        self.scenario = scenario

    def test_cached_updated_finished(self):
        self.fake("zip")
        self.start()
        self.finish()
        self.assertEqual(self.events, ["cached", "updated", "finished"])
        self.assertEqual(self.modals, [("preview", [])])

    def test_shutdown_while_queued(self):
        self.after_message = lambda m: self.service.shutdown()
        self.start()
        self.finish()
        self.assertTrue(self.service.stopping)
        self.assertFalse(self.modals)

    def test_deleted_owner(self):
        self.after_message = lambda m: delete(self.tab)
        self.start()
        self.finish()
        self.assertEqual(self.events[0], "cached")
        self.assertFalse(self.modals)

    def test_closed_dialog(self):
        self.after_message = lambda m: self.dialog.cancel_requests()
        self.start()
        self.finish()
        self.assertEqual(self.events[0], "cached")
        self.assertFalse(self.modals)

    def test_crash_and_deadline(self):
        for scenario in ("crash", "hang"):
            self.fake(scenario)
            self.service.DEADLINE_MS = 2500 if scenario == "crash" else 150
            self.start()
            self.finish()
        self.assertEqual(self.events, ["failed", "finished"] * 2)
        self.assertEqual(len(self.errors), 2)
        self.assertFalse(self.modals)

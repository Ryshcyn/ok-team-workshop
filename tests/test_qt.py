"""Real Qt event-loop tests, with isolated fake transport and host-widget adapters.

These are not a claim of an interactive OK-WW host acceptance run.
"""
import ast
import base64
from datetime import datetime
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from urllib.parse import urlparse
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QEventLoop, QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget)
import WorkshopData as data
import WorkshopJobs as jobs
from test_data import index_bytes, zip_bytes

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


def wait_until(predicate, timeout=3000):
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(5)
    poll.timeout.connect(lambda: loop.quit() if predicate() else None)
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    poll.start()
    deadline.start(timeout)
    if not predicate():
        loop.exec()
    poll.stop()
    deadline.stop()
    return predicate()


class DialogAdapter(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.panel = QWidget(self)
        self.body = QVBoxLayout(self.panel)
        self.ok_button = QPushButton(self)
        self.cancel_button = QPushButton(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.panel)

    def tr(self, text):
        return text

    def set_dialog_title(self, title):
        self.setWindowTitle(title)

    def set_cancel_visible(self, visible):
        self.cancel_button.setVisible(visible)


class ButtonAdapter(QPushButton):
    def __init__(self, text, **kwargs):
        super().__init__(text)


class ComboAdapter(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)


def ui_scope(service):
    scope = dict(globals())
    scope.update(TranslatedDialog=DialogAdapter, Button=ButtonAdapter, ComboBox=ComboAdapter,
                 get_english_char_name=lambda name: name, translate_ui=lambda text: text,
                 WORKSHOP_DATA=data, WORKSHOP_JOBS=SimpleNamespace(manager=lambda app: service),
                 WORKSHOP_INDEX_URLS=data.INDEX_URLS)
    tree = ast.parse((ROOT / "WorkshopTab.py").read_text(encoding="utf-8"))
    selected = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))
                and node.name in ("workshop_codes_from_index", "format_workshop_local_time", "WorkshopDialog")]
    exec(compile(ast.Module(body=selected, type_ignores=[]), "WorkshopTab-test-adapter", "exec"), scope)
    return scope


class QtTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="工坊 Qt-")
        self.addCleanup(self.temp.cleanup)
        self.service = jobs.WorkshopJobs(APP, ROOT / "tests" / "fixtures" / "fake_worker.py", self.temp.name)
        self.addCleanup(self.service.shutdown)
        self.owner = QObject()

    def request(self, scenario="slow", **kwargs):
        return self.service.request({"kind": "index", "urls": data.INDEX_URLS, "scenario": scenario, **kwargs}, self.owner)

    def test_A11_duplicate_refresh_and_bounded_concurrency(self):
        first = self.request()
        second = self.request(refresh=True)
        messages = [[], []]
        first.message.connect(messages[0].append)
        second.message.connect(messages[1].append)
        self.assertEqual(len(self.service.jobs), 1)
        for i in range(8):
            self.request("hang", sequence=i)
        self.assertTrue(wait_until(lambda: sum(j["process"] is not None for j in self.service.jobs.values()) == 2))
        self.assertEqual(sum(j["process"] is not None for j in self.service.jobs.values()), 2)
        self.assertTrue(wait_until(lambda: bool(messages[0])))
        self.assertEqual(messages[0], messages[1])

    def test_A12_close_dialog_during_request(self):
        owner = QWidget()
        ticket = self.service.request({"kind": "index", "urls": data.INDEX_URLS, "scenario": "hang"}, owner)
        messages = []
        ticket.message.connect(messages.append)
        self.assertTrue(wait_until(lambda: any(j["process"] and j["process"].state() == QProcess.Running
                                                   for j in self.service.jobs.values())))
        owner.deleteLater()
        self.assertTrue(wait_until(lambda: not self.service.jobs))
        self.assertEqual(messages, [])

    def test_A13_shutdown_stops_owned_worker(self):
        self.request("hang")
        self.assertTrue(wait_until(lambda: any(j["process"] and j["process"].state() == QProcess.Running
                                                   for j in self.service.jobs.values())))
        processes = [j["process"] for j in self.service.jobs.values()]
        started = time.monotonic()
        self.service.shutdown()
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertTrue(all(p.state() == QProcess.NotRunning for p in processes))
        self.assertEqual(self.service.jobs, {})

    def test_A13_application_quit_signal_cleans_worker(self):
        result = subprocess.run([sys.executable, str(ROOT / "tests" / "fixtures" / "shutdown_app.py")],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("shutdown PASS", result.stdout)

    def test_cached_archive_previewed_once_even_if_background_refresh_finishes(self):
        scope = ui_scope(self.service)
        tree = ast.parse((ROOT / "WorkshopTab.py").read_text(encoding="utf-8"))
        methods = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "CharacterCodeTab")
        selected = [node for node in methods.body if isinstance(node, ast.FunctionDef)
                    and node.name in ("_import_workshop_code", "_workshop_archive_message")]
        scope.update(urlparse=urlparse, tempfile=tempfile, WORKSHOP_ARCHIVE_HOSTS=data.ARCHIVE_HOSTS,
                     WORKSHOP_TEAMS_ALL_URL=data.INDEX_URLS[0], show_info_bar=lambda *args, **kwargs: None)
        exec(compile(ast.Module(body=selected, type_ignores=[]), "archive-slots", "exec"), scope)
        service = self.service
        scope["WORKSHOP_JOBS"] = SimpleNamespace(manager=lambda app: SimpleNamespace(
            request=lambda request, owner: service.request(dict(request, scenario="zip"), owner)))
        calls = []
        tab_type = type("ArchiveTab", (QWidget,), {
            "_import_workshop_code": scope["_import_workshop_code"],
            "_workshop_archive_message": scope["_workshop_archive_message"],
            "tr": lambda self, text: text,
            "_preview_and_import_archive": lambda self, path, **kwargs: calls.append(Path(path).read_bytes())})
        tab = tab_type()
        dialog = scope["WorkshopDialog"]([])
        tab._workshop_dialog = dialog
        tab._import_workshop_code({"rawUrl": "https://raw.githubusercontent.com/fixture/team.zip"}, dialog)
        self.assertTrue(wait_until(lambda: not dialog._archive_ticket.active))
        self.assertEqual(len(calls), 1)
        self.assertEqual(data.validate_content(data.source_identity("zip", ["https://raw.githubusercontent.com/fixture/team.zip"]),
                                               calls[0])["name"], "Fixture")
        dialog.deleteLater()
        tab.deleteLater()

    def test_A18_heartbeat_during_simulated_timeout(self):
        beats = []
        timer = QTimer()
        timer.setInterval(10)
        timer.timeout.connect(lambda: beats.append(time.monotonic()))
        timer.start()
        start = time.monotonic()
        ticket = self.request()
        messages = []
        ticket.message.connect(messages.append)
        self.assertTrue(wait_until(lambda: not ticket.active))
        timer.stop()
        elapsed = (time.monotonic() - start) * 1000
        self.assertGreater(len(beats), 10)
        self.assertEqual(messages[-1]["state"], "failed")
        print(json.dumps({"A18_elapsed_ms": round(elapsed, 1), "heartbeat_ticks": len(beats),
                          "max_gap_ms": round(max(b-a for a, b in zip(beats, beats[1:])) * 1000, 1)}))

    def test_hard_deadline_and_retry_after_cancel(self):
        self.service.DEADLINE_MS = 200
        ticket = self.request("hang")
        messages = []
        ticket.message.connect(messages.append)
        self.assertTrue(wait_until(lambda: not self.service.jobs))
        self.assertIn("timed out", messages[0]["error"])
        self.service.DEADLINE_MS = 3000
        retry = self.request()
        self.assertTrue(wait_until(lambda: not retry.active))

    def test_pythonw_host_uses_console_worker_for_protocol(self):
        with patch.object(jobs.sys, "executable", str(Path(sys.executable).with_name("pythonw.exe"))):
            self.assertEqual(Path(jobs.worker_python()).name, "python.exe")

    def test_real_worker_warm_cache_54_teams_82_codes(self):
        self.service.shutdown()
        self.service = jobs.WorkshopJobs(APP, cache_dir=self.temp.name)
        self.addCleanup(self.service.shutdown)
        data.Cache(self.temp.name).write(data.source_identity("index", data.INDEX_URLS), index_bytes())
        scope = ui_scope(self.service)
        start = time.monotonic()
        dialog = scope["WorkshopDialog"]([])
        dialog.start_loading()
        self.assertTrue(wait_until(lambda: dialog._has_data))
        elapsed = (time.monotonic() - start) * 1000
        self.assertEqual(dialog.table.rowCount(), 82)
        self.assertEqual(dialog.char_filter_combo.count(), 57)
        self.assertIn("Cached / Offline", dialog.status_label.text())
        self.assertLess(elapsed, 300)
        print(json.dumps({"warm_cache_display_ms": round(elapsed, 1), "teams": 54, "codes": 82}))
        dialog.cancel_requests()
        dialog.deleteLater()

    def test_ui_failure_keeps_cached_rows_and_retry(self):
        scope = ui_scope(self.service)
        dialog = scope["WorkshopDialog"]([])
        message = {"state": "cached", "content": base64.b64encode(index_bytes()).decode(), "refreshed": time.time()}
        dialog._workshop_message(message)
        dialog._workshop_message({"state": "failed"})
        self.assertEqual(dialog.table.rowCount(), 82)
        self.assertIn("Cached / Offline", dialog.status_label.text())
        self.assertEqual(dialog.refresh_button.text(), "Retry")
        dialog.search_edit.setText("繁體中文")
        self.assertEqual(dialog.table.rowCount(), 82)
        dialog.deleteLater()

    def test_cold_ui_failure_is_visible(self):
        scope = ui_scope(self.service)
        dialog = scope["WorkshopDialog"]([])
        dialog._workshop_message({"state": "failed"})
        self.assertIn("No cached data", dialog.status_label.text())
        dialog.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)

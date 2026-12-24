"""Boundary regressions using the original import inspector, never imported code."""
import ast
import base64
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import WorkshopData as data
from test_data import zip_bytes


def extract(path, names, scope):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            nodes.append(node)
        elif isinstance(node, ast.ClassDef):
            nodes.extend(item for item in node.body if isinstance(item, ast.FunctionDef) and item.name in names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), scope)


class IntegrationTests(unittest.TestCase):
    def test_A14_cached_zip_still_inspected_and_requires_confirmation(self):
        classes = {name: type(name, (), {}) for name in ("Alpha", "Beta", "Gamma")}
        inspected = []
        scope = dict(ast=ast, Path=Path, json=json, zipfile=zipfile,
                     TEAM_MANIFEST_FILE="team.json", _registered_char_classes=lambda: classes,
                     get_english_char_name=lambda cls: cls.__name__,
                     normalize_team=lambda members: tuple(sorted(c.__name__ if isinstance(c, type) else c for c in members)))
        extract(ROOT / "vendor" / "CustomCharLoader.py", {"inspect_team_archive", "_validate_character_code"}, scope)
        inspector = scope["inspect_team_archive"]

        def inspect(path):
            inspected.append(Path(path).read_bytes())
            return inspector(path)

        imports = []
        confirmed = [False]
        previewed = []

        def preview(*args):
            previewed.append(args)
            return SimpleNamespace(exec=lambda: confirmed[0])

        scope.update(inspect_team_archive=inspect, ImportTeamDialog=preview,
                     translate_ui=lambda text: text, import_custom_team=imports.append,
                     show_info_bar=lambda *args, **kwargs: None)
        extract(ROOT / "WorkshopTab.py", {"_preview_and_import_archive"}, scope)
        tab = SimpleNamespace(tr=lambda text: text, window=lambda: None,
                              _refresh_team_list=lambda team: None, _reload_live_team_code=lambda team: 0)
        with tempfile.TemporaryDirectory() as directory:
            source = data.source_identity("zip", ["https://raw.githubusercontent.com/fixture/team.zip"])
            cache = data.Cache(directory)
            cache.write(source, zip_bytes())
            path = Path(directory) / "preview.zip"
            path.write_bytes(cache.read(source)["content"])
            self.assertFalse(scope["_preview_and_import_archive"](tab, path))
            self.assertEqual(imports, [])
            confirmed[0] = True
            self.assertTrue(scope["_preview_and_import_archive"](tab, path))
            self.assertEqual(len(imports), 1)
            self.assertEqual(len(previewed), 2)
            self.assertEqual(len(inspected), 2)
            # The fixture's raise statement would fail this test if code executed.

    def test_A19_build_and_self_update_module_contract(self):
        spec = importlib.util.spec_from_file_location("workshop_build", ROOT / "scripts" / "build.py")
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        for name in ("WorkshopData.py", "WorkshopJobs.py"):
            self.assertIn(name, build.FILES)
        self.assertGreater(build.check_translations((ROOT / "WorkshopTab.py").read_text(encoding="utf-8")), 100)
        scope = dict(re=re, Path=Path, zipfile=zipfile, tempfile=tempfile,
                     COMPAT_BEGIN="# >>> ok-workshop compatibility", COMPAT_END="# <<< ok-workshop compatibility",
                     EXTRAS_BEGIN="# >>> ok-workshop extras", EXTRAS_END="# <<< ok-workshop extras",
                     LOCAL_FILES=("TeamCodeCompat.py", "WorkshopExtras.py", "vendor/CustomCharLoader.py", "LOCAL_PATCH.md"))
        extract(ROOT / "WorkshopExtras.py", {"_extract_block", "_needs_import", "_inject", "_read_archive",
                "_plugin_files", "merge_local_build", "_remove_tree"}, scope)
        module = ModuleType("ok.core.script_packager")
        module.inspect_script_archive = lambda path: {"file_name": "ok_team_workshop"}
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {"ok.core.script_packager": module}):
            plugin = Path(directory) / "ok_team_workshop"
            plugin.mkdir()
            for name in ("WorkshopTab.py", "WorkshopJobs.py"):
                shutil.copy2(ROOT / name, plugin / name)
            archive = Path(directory) / "future.zip"
            with zipfile.ZipFile(archive, "w") as target:
                for name in ("manifest.json", "WorkshopTab.py", "WorkshopData.py", "WorkshopJobs.py"):
                    target.writestr(name, (ROOT / name).read_bytes())
            merged, temporary = scope["merge_local_build"](archive, plugin)
            self.addCleanup(shutil.rmtree, temporary)
            with zipfile.ZipFile(merged) as target:
                self.assertEqual(target.read("WorkshopData.py"), (ROOT / "WorkshopData.py").read_bytes())
            old = Path(directory) / "old.zip"
            with zipfile.ZipFile(old, "w") as target:
                target.writestr("manifest.json", (ROOT / "manifest.json").read_bytes())
                target.writestr("WorkshopTab.py", "# legacy page")
            with self.assertRaisesRegex(ValueError, "离线"):
                scope["merge_local_build"](old, plugin)

    def test_unsaved_guard_precedes_dialog_and_duplicate_open(self):
        events = []
        scope = {"WorkshopDialog": lambda *args, **kwargs: events.append("created")}
        extract(ROOT / "WorkshopTab.py", {"_open_workshop"}, scope)
        tab = SimpleNamespace(_guard_unsaved_changes=lambda: False)
        scope["_open_workshop"](tab)
        self.assertEqual(events, [])
        tab._guard_unsaved_changes = lambda: True
        tab._workshop_dialog = object()
        scope["_open_workshop"](tab)
        self.assertEqual(events, [])

    def test_no_network_calls_left_in_workshop_ui(self):
        tree = ast.parse((ROOT / "WorkshopTab.py").read_text(encoding="utf-8"))
        self.assertFalse(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                             and node.func.id in ("urlopen", "fetch_workshop_json", "fetch_all_workshop_teams")
                             for node in ast.walk(tree)))


if __name__ == "__main__":
    unittest.main(verbosity=2)

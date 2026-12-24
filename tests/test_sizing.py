"""Geometry regression and optional isolated host-kit visual probe (no app startup)."""
import argparse
import ast
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect, QTimer
from PySide6.QtGui import QFont, QFontDatabase
from test_qt import APP, ROOT, QWidget, Qt, ui_scope


class GeometryTests(unittest.TestCase):
    def test_logical_matrix(self):
        dialog = ui_scope(None)["WorkshopDialog"]
        for w, h, scale in [(1920, 1080, s) for s in (1, 1.25, 1.5, 1.75, 2)] + [
                (1366, 768, 1), (2560, 1440, 1), (3840, 2160, 2), (700, 460, 1)]:
            with self.subTest(size=(w, h), scale=scale):
                bounds = QRect(50, 20, round(w / scale), round(h / scale))
                rect = dialog.panel_rect(bounds)
                self.assertTrue(bounds.contains(rect))
                self.assertEqual(rect.width(), min(1100, bounds.width() - 48))
                self.assertEqual(rect.height(), min(820, bounds.height() - 48))

    def test_partial_screen_negative_origin(self):
        dialog = ui_scope(None)["WorkshopDialog"]
        available = QRect(-1600, 0, 1600, 900)
        parent = SimpleNamespace(rect=lambda: QRect(0, 0, 1300, 700),
                                 screen=lambda: SimpleNamespace(availableGeometry=lambda: QRect(available)),
                                 mapFromGlobal=lambda point: point - QRect(-800, 100, 1, 1).topLeft())
        bounds = dialog._visible_bounds(SimpleNamespace(parentWidget=lambda: parent))
        self.assertEqual(bounds, QRect(0, 0, 800, 700))
        self.assertTrue(bounds.contains(dialog.panel_rect(bounds)))

    def test_manual_width_survives_move_resize_and_density_changes(self):
        cls = ui_scope(None)["WorkshopDialog"]
        parent = QWidget()
        widget = cls([], parent=parent)
        for scale in (1, 1.25, 1.5, 1.75, 2):
            for width in (1400, 740, 1000, 1600):
                parent.resize(round(width / scale), 600)
                parent.move(width // 10, 20)
                widget._fit()
                if width == 1400 and scale == 1:
                    widget.table.setColumnWidth(3, 220)
                    widget.table.setColumnWidth(4, 260)
                self.assertEqual([widget.table.columnWidth(i) for i in (3, 4)], [220, 260])
                self.assertTrue(parent.rect().contains(widget.panel.geometry()))
                self.assertEqual(widget.table.columnWidth(0), 135 if widget.panel.width() < 960 else 185)
        # A manually chosen size equal to the opposite preset remains manual.
        widget._visible_bounds = lambda: parent.rect()
        parent.resize(1400, 800)
        widget._fit()
        widget.table.setColumnWidth(2, 95)
        for width in (700, 1400):
            parent.resize(width, 600)
            widget._fit()
            self.assertEqual(widget.table.columnWidth(2), 95)
        parent.deleteLater()

    def test_legacy_constructor_and_no_fit(self):
        dialog = ui_scope(None)["WorkshopDialog"]
        window = QWidget()
        window.resize(740, 480)
        widget = dialog([], parent=window)
        widget._fit()
        self.assertTrue(window.rect().contains(widget.panel.geometry()))
        self.assertGreater(widget.panel.width(), 440)
        widget.deleteLater()


def load_page(page, kit, locale):
    # Resolve only the UI kit. Avoid host package startup, tasks and plugin hooks.
    for name in ("ok", "ok.ui", "ok.ui.qt", "ok.ui.qt.kit"):
        package = ModuleType(name)
        package.__path__ = [str(kit)] if name.endswith(".kit") else []
        sys.modules[name] = package
    from ok.ui.qt.kit.dialogs import Dialog
    from ok.ui.qt.kit.buttons import Button
    from ok.ui.qt.kit.inputs import ComboBox
    tree = ast.parse(page.read_text(encoding="utf-8"))
    tables = next(ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign)
                  and getattr(n.targets[0], "id", "") == "_locale_fallbacks")
    scope = ui_scope(None)
    scope.update(Dialog=Dialog, Button=Button, ComboBox=ComboBox,
                 translate_ui=lambda text: tables.get(locale, {}).get(text, text))
    nodes = [n for n in tree.body if isinstance(n, ast.ClassDef)
             and n.name in ("TranslatedDialog", "WorkshopDialog")]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "isolated-dialog", "exec"), scope)
    return scope


def probe(args):
    if sys.platform == "win32":
        font = Path(os.environ["WINDIR"]) / "Fonts" / "msjh.ttc"
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
            APP.setFont(QFont("Microsoft JhengHei", 10))
    args.output.mkdir(parents=True, exist_ok=False)
    scope = load_page(args.page, args.kit, args.locale)
    codes = [dict(name=f"測試 {i}", team="A,B,C", members=["星河", "晨曦", "月光"],
                  author="測試作者", version="1.0", timestamp=1760000000,
                  description=f"第 {i+1} 組 · 繁體中文長說明，請確認表格寬度、角色輪替與技能順序。\n第二行")
             for i in range(82)]

    class Window(QWidget):
        simulated = None

        def screen(self):
            if self.simulated:
                return SimpleNamespace(availableGeometry=lambda: QRect(self.mapToGlobal(self.rect().topLeft()),
                                                                      self.simulated.size()))
            return super().screen()

    window = Window()
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    rows = []
    for label, w, h in (("desktop", 1920, 1080), ("small", 740 * window.devicePixelRatioF(), 480 * window.devicePixelRatioF()), ("laptop", 1366, 768),
                        ("qhd", 2560, 1440), ("uhd", 3840, 2160), ("native", 1200, 760)):
        scale = window.devicePixelRatioF()
        window.simulated = None if label == "native" else QRect(0, 0, round(w/scale), round(h/scale))
        if window.simulated:
            window.resize(window.simulated.size())
        else:
            window.resize(1200, 760)
            window.move(window.screen().availableGeometry().topLeft())
        dialog = scope["WorkshopDialog"](codes, parent=window)
        initial = dialog.panel.width()
        QTimer.singleShot(10, dialog.accept)
        dialog.exec()
        dialog.open()
        dialog._fit()
        if label == "desktop":
            window.resize(window.width()-100, window.height()-50)
            assert dialog.size() == window.size()
            window.resize(window.width()+100, window.height()+50)
        dialog.panel.layout().activate()
        dialog.table.doItemsLayout()
        panel = dialog.panel.geometry()
        bar = dialog.table.horizontalScrollBar()
        if label in ("desktop", "small", "native"):
            assert dialog.grab().save(str(args.output / (label + ".png")))
        record = dict(case=label, platform=APP.platformName(), locale=args.locale, dpr=scale,
                      simulated=bool(window.simulated), available=window.screen().availableGeometry().getRect(),
                      dialog=dialog.geometry().getRect(), panel=panel.getRect(), initial=initial,
                      viewport=dialog.table.viewport().width(), horizontal=[bar.minimum(), bar.maximum()])
        rows.append(record)
        print(json.dumps(record), flush=True)
        if args.before:
            assert initial == 1100 and panel.width() == 440
        else:
            assert dialog._visible_bounds().contains(panel)
            assert panel == dialog.panel_rect(dialog._visible_bounds())
            assert dialog.panel.rect().contains(dialog.ok_button.geometry()) and dialog.ok_button.isVisible()
            if panel.width() >= 900:
                assert bar.maximum() == 0
            assert dialog.table.item(0, 1).toolTip() == codes[0]["description"]
            dialog.search_edit.setText("第 12 組")
            assert dialog.table.rowCount() == 1
            selected = []
            dialog.import_requested.connect(selected.append)
            dialog.table.cellWidget(0, 5).findChild(scope["Button"]).click()
            assert selected == [codes[11]]
            def accept_preview():
                preview = window.findChildren(scope["TranslatedDialog"])[-1]
                preview.accept()
            QTimer.singleShot(20, accept_preview)
            timeout = QTimer(dialog)
            timeout.setSingleShot(True)
            timeout.timeout.connect(APP.quit)
            timeout.start(2000)
            dialog._on_row_double_clicked(0, 0)
            timeout.stop()
            assert selected == [codes[11], codes[11]]
        if label == "desktop" and not args.before:
            dialog.table.setColumnWidth(3, 220)
            dialog.table.setColumnWidth(4, 260)
            window.move(40, 40)
            for width in (740, 1350, 680, 1450):
                window.resize(width, 540)
                assert [dialog.table.columnWidth(i) for i in (3, 4)] == [220, 260]
                assert dialog._visible_bounds().contains(dialog.panel.geometry())
            record["manual_widths_after_move_resize"] = [dialog.table.columnWidth(i) for i in (3, 4)]
        dialog.reject()
        dialog.deleteLater()
    (args.output / "geometry.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--page", type=Path, default=ROOT / "WorkshopTab.py")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", action="store_true")
    parser.add_argument("--locale", default="zh_TW")
    probe(parser.parse_args())

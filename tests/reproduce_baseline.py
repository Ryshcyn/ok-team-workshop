"""Measure the upstream synchronous slot using a fake transport, without the host.

Run with a Python that provides PySide6. No network or community code is run.
The fixture is the unmodified upstream slot at 071350f.
"""
import ast
import json
from pathlib import Path
import time
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QTimer


def measure():
    source = (Path(__file__).parent / "fixtures" / "upstream_open_workshop.py").read_text()
    tree = ast.parse(source)
    ticks = []
    events = []
    app = QCoreApplication.instance() or QCoreApplication([])
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()

    def slow_failure():
        time.sleep(0.4)
        raise TimeoutError("simulated socket timeout")

    scope = {"fetch_all_workshop_teams": slow_failure,
             "show_info_bar": lambda *args, **kwargs: events.append("error")}
    exec(compile(tree, "upstream-slot", "exec"), scope)
    tab = SimpleNamespace(_guard_unsaved_changes=lambda: True, window=lambda: None,
                          tr=lambda text: text)
    result = {}

    def invoke():
        before = len(ticks)
        start = time.monotonic()
        scope["_open_workshop"](tab)
        result.update(elapsed_ms=round((time.monotonic() - start) * 1000, 1),
                      heartbeat_ticks_during_request=len(ticks) - before,
                      error_shown=events == ["error"])
        app.quit()

    QTimer.singleShot(40, invoke)
    app.exec()
    assert result["elapsed_ms"] >= 390
    assert result["heartbeat_ticks_during_request"] == 0
    assert result["error_shown"]
    print(json.dumps(result))


if __name__ == "__main__":
    measure()

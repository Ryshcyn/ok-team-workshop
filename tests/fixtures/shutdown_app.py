"""Check the real aboutToQuit connection in a disposable Qt application."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PySide6.QtCore import QCoreApplication, QObject, QProcess, QTimer
from WorkshopJobs import WorkshopJobs

app = QCoreApplication([])
owner = QObject()
service = WorkshopJobs(app, Path(__file__).with_name("fake_worker.py"))
service.request({"kind": "index", "urls": [], "scenario": "hang"}, owner)
processes = []
finished_states = []


def quit_app():
    processes.extend(job["process"] for job in service.jobs.values())
    assert processes and all(process.state() == QProcess.Running for process in processes)
    for process in processes:
        process.finished.connect(lambda code, status, p=process: finished_states.append(p.state()))
    app.quit()


QTimer.singleShot(150, quit_app)
QTimer.singleShot(2000, app.quit)
app.exec()
assert service.stopping and not service.jobs
assert len(finished_states) == len(processes) and all(state == QProcess.NotRunning for state in finished_states)
print("Application shutdown PASS")

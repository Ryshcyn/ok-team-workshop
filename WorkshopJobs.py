"""Bounded Qt process jobs; no HTTP, DNS or downloaded Python runs in the GUI.

An owned process gives DNS resolution a hard deadline and deterministic shutdown
without terminating Qt threads. Subscribers are QObjects and can detach safely.
"""
import json
import logging
from pathlib import Path
import sys

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


def worker_python():
    executable = Path(sys.executable)
    # GUI hosts often run pythonw.exe, which has no standard streams. The
    # worker protocol needs the sibling console interpreter with redirected I/O.
    if executable.name.lower() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    return str(executable)


class Ticket(QObject):
    message = Signal(object)
    finished = Signal()

    def __init__(self, manager, key, parent):
        super().__init__(parent)
        self.manager = manager
        self.key = key
        self.active = True

    def cancel(self):
        if self.active:
            self.active = False
            self.manager.detach(self)


class WorkshopJobs(QObject):
    MAX_ACTIVE = 2
    MAX_QUEUED = 8
    DEADLINE_MS = 40_000
    MAX_OUTPUT = 30_000_000

    def __init__(self, app, worker=None, cache_dir=None):
        super().__init__(app)
        self.worker = Path(worker or Path(__file__).with_name("WorkshopData.py"))
        self.cache_dir = cache_dir
        self.jobs = {}
        self.stopping = False
        app.aboutToQuit.connect(self.shutdown)

    def request(self, request, owner):
        key = json.dumps({k: v for k, v in request.items() if k != "refresh"}, sort_keys=True)
        if self.stopping:
            raise RuntimeError("Workshop is shutting down")
        if key in self.jobs and self.jobs[key]["failed"]:
            raise RuntimeError("Previous workshop request is stopping; retry shortly")
        if key not in self.jobs:
            if len(self.jobs) >= self.MAX_ACTIVE + self.MAX_QUEUED:
                raise RuntimeError("Too many workshop requests")
            self.jobs[key] = {"request": request, "tickets": [], "process": None,
                              "buffer": bytearray(), "messages": [], "failed": False}
        job = self.jobs[key]
        ticket = Ticket(self, key, owner)
        job["tickets"].append(ticket)
        # QObject destruction removes subscriptions, even if callers forget cancel().
        ticket.destroyed.connect(lambda _=None, k=key, t=ticket: self._destroyed(k, t))
        QTimer.singleShot(0, self._pump)
        if job["messages"]:
            QTimer.singleShot(0, ticket, lambda: self._replay(ticket))
        return ticket

    def _replay(self, ticket):
        if ticket.active and ticket.key in self.jobs:
            for message in self.jobs[ticket.key]["messages"]:
                ticket.message.emit(message)

    def _destroyed(self, key, ticket):
        if key in self.jobs:
            self.jobs[key]["tickets"] = [t for t in self.jobs[key]["tickets"] if t is not ticket]
            self._cancel_empty(key)

    def detach(self, ticket):
        self._destroyed(ticket.key, ticket)

    def _cancel_empty(self, key):
        job = self.jobs.get(key)
        if job and not job["tickets"]:
            if job["process"] is not None:
                job["failed"] = True
                job["process"].kill()
            else:
                del self.jobs[key]

    def _pump(self):
        if self.stopping:
            return
        active = sum(job["process"] is not None for job in self.jobs.values())
        for key, job in list(self.jobs.items()):
            if active >= self.MAX_ACTIVE:
                break
            if job["process"] is not None:
                continue
            process = QProcess(self)
            timer = QTimer(process)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda k=key: self._abort(k, "Workshop request timed out."))
            job.update(process=process, timer=timer)
            process.readyReadStandardOutput.connect(lambda k=key: self._read(k))
            # Drain stderr, but do not expose local tracebacks or paths in UI/logs.
            process.readyReadStandardError.connect(process.readAllStandardError)
            process.finished.connect(lambda code, status, k=key: self._done(k, code))
            process.errorOccurred.connect(lambda error, k=key: self._process_error(k, error))
            process.started.connect(lambda k=key: self._send(k))
            arguments = ["-u", str(self.worker)]
            if self.cache_dir is not None:
                arguments.extend(["--cache-dir", str(self.cache_dir)])
            process.start(worker_python(), arguments)
            timer.start(self.DEADLINE_MS)
            active += 1

    def _send(self, key):
        job = self.jobs.get(key)
        if job:
            job["process"].write(json.dumps(job["request"]).encode("utf-8") + b"\n")
            job["process"].closeWriteChannel()

    def _process_error(self, key, error):
        if error == QProcess.FailedToStart:
            self._abort(key, "Workshop worker could not start.")
            self._done(key, -1)

    def _emit(self, job, message):
        # Only fixed category tokens cross the logging boundary.
        if message.get("cache_write_failed") or message.get("cache_read_failed"):
            logging.getLogger(__name__).warning("workshop: cache_failure")
        if message["state"] == "failed":
            categories = message.get("categories")
            allowed = ("timeout", "network", "invalid_data")
            safe = [name for name in allowed if isinstance(categories, list) and name in categories]
            logging.getLogger(__name__).warning("workshop: %s", ",".join(safe) or "worker_failure")
        job["messages"].append(message)
        for ticket in list(job["tickets"]):
            if ticket.active:
                ticket.message.emit(message)

    def _read(self, key):
        job = self.jobs.get(key)
        if not job:
            return
        job["buffer"].extend(bytes(job["process"].readAllStandardOutput()))
        if len(job["buffer"]) > self.MAX_OUTPUT:
            self._abort(key, "Workshop response is too large.")
            return
        while b"\n" in job["buffer"] and not job["failed"]:
            line, _, rest = job["buffer"].partition(b"\n")
            job["buffer"] = bytearray(rest)
            try:
                message = json.loads(line)
                if not isinstance(message, dict) or message.get("state") not in ("cached", "updated", "failed"):
                    raise ValueError()
                self._emit(job, message)
            except (ValueError, TypeError):
                self._abort(key, "Workshop worker returned invalid data.")

    def _abort(self, key, error):
        job = self.jobs.get(key)
        if job and not job["failed"]:
            job["failed"] = True
            categories = ["timeout"] if error == "Workshop request timed out." else []
            self._emit(job, {"state": "failed", "error": error, "categories": categories})
            if job["process"] is not None:
                job["process"].kill()

    def _done(self, key, code):
        job = self.jobs.get(key)
        if not job:
            return
        self._read(key)
        if not job["failed"] and (code != 0 or not job["messages"] or job["buffer"]):
            self._abort(key, "Workshop worker stopped before completing the request.")
        self.jobs.pop(key, None)
        job["timer"].stop()
        for ticket in list(job["tickets"]):
            if ticket.active:
                ticket.active = False
                ticket.finished.emit()
        job["process"].deleteLater()
        QTimer.singleShot(0, self._pump)

    def shutdown(self):
        if self.stopping:
            return
        self.stopping = True
        processes = [job["process"] for job in self.jobs.values() if job["process"] is not None]
        for job in self.jobs.values():
            for ticket in job["tickets"]:
                ticket.active = False
        for process in processes:
            process.kill()  # Only processes created and owned by this manager.
        for process in processes:
            process.waitForFinished(1000)
        self.jobs.clear()


def manager(app):
    if not hasattr(app, "_workshop_jobs"):
        app._workshop_jobs = WorkshopJobs(app)
    return app._workshop_jobs

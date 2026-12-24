import tempfile
import unittest
from urllib.error import URLError

from test_data import Transport, data
from WorkshopJobs import WorkshopJobs


class Diagnostics(unittest.TestCase):
    def test_only_safe_categories_logged(self):
        secret = "private/fixture/secret"
        with tempfile.TemporaryDirectory() as root:
            cache = data.Cache(root)
            source = data.source_identity("index", data.INDEX_URLS)
            cache.path(source).write_bytes(b"bad")
            for item, expected in [(URLError(TimeoutError(secret)), "timeout"),
                                   (ConnectionRefusedError(secret), "network"), (secret.encode(), "invalid_data")]:
                messages = []
                data.run_request(source, messages.append, cache, Transport(item, item))
                self.assertEqual(messages[0]["categories"], [expected])
                messages[0]["categories"].append(secret)
                with self.assertLogs("WorkshopJobs", "WARNING") as records:
                    WorkshopJobs._emit(None, {"messages": [], "tickets": []}, messages[0])
                log = " ".join(records.output)
                self.assertIn(expected, log)
                self.assertIn("cache_failure", log)
                self.assertNotIn(secret, log)

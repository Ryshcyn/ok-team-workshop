import base64
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import WorkshopData as data


def index_bytes():
    teams = []
    for i in range(54):
        members = ["Alpha", "Beta", "Char" + str(i)]
        codes = [{"name": "繁體中文設定 " + str(i), "author": "Fixture", "timestamp": i,
                  "rawUrl": "https://raw.githubusercontent.com/yamadafz/ok-ww-char-code/main/codes/test.zip"}]
        if i < 28:
            codes.append(dict(codes[0], timestamp=i + 100))
        teams.append({"team": ",".join(members), "members": members, "codes": codes})
    return json.dumps({"teams": teams}, ensure_ascii=False).encode()


def zip_bytes(bad_name=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("team.json", json.dumps({"name": "Fixture", "description": "Offline test",
                         "author": "Fixture", "version": "1", "team": "Alpha,Beta,Gamma"}))
        for name in ("Alpha", "Beta", "Gamma"):
            archive.writestr(bad_name if bad_name and name == "Alpha" else name + ".py",
                             "raise RuntimeError('must never execute')\nclass " + name + ": pass\n")
    return output.getvalue()


class Response(io.BytesIO):
    def __init__(self, content, url):
        super().__init__(content)
        self.url = url

    def geturl(self):
        return self.url


class Transport:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request.full_url, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Response(answer, request.full_url)


class DataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="工坊測試-")
        self.addCleanup(self.temp.cleanup)
        self.clock = [1000000.0]
        self.cache = data.Cache(Path(self.temp.name) / "快取", clock=lambda: self.clock[0])
        self.request = {"kind": "index", "urls": list(data.INDEX_URLS)}
        self.source = data.source_identity(**self.request)

    def run_job(self, transport, refresh=False):
        messages = []
        data.run_request(dict(self.request, refresh=refresh), messages.append, self.cache, transport)
        return messages

    def test_A01_cold_online_54_teams_82_codes(self):
        messages = self.run_job(Transport(index_bytes()))
        self.assertEqual([m["state"] for m in messages], ["updated"])
        payload = json.loads(self.cache.read(self.source)["content"])
        self.assertEqual(len(payload["teams"]), 54)
        self.assertEqual(sum(len(t["codes"]) for t in payload["teams"]), 82)

    def test_A02_cold_offline_explicit_error(self):
        result = self.run_job(Transport(socket.gaierror(), ConnectionRefusedError()))
        self.assertEqual(result[0]["state"], "failed")
        self.assertFalse(result[0]["has_cache"])
        self.assertIsNone(self.cache.read(self.source))

    def test_A03_warm_online_and_manual_refresh(self):
        self.cache.write(self.source, index_bytes())
        transport = Transport(index_bytes())
        self.assertEqual([m["state"] for m in self.run_job(transport)], ["cached"])
        self.assertEqual(transport.calls, [])
        self.assertEqual([m["state"] for m in self.run_job(transport, True)], ["cached", "updated"])

    def test_A04_warm_offline_no_network_needed(self):
        self.cache.write(self.source, index_bytes())
        self.assertEqual(self.run_job(Transport())[0]["state"], "cached")

    def test_A05_expired_offline_last_known_good(self):
        self.cache.write(self.source, index_bytes())
        previous = self.cache.path(self.source).read_bytes()
        self.clock[0] += data.TTL + 1
        messages = self.run_job(Transport(TimeoutError(), TimeoutError()))
        self.assertEqual([m["state"] for m in messages], ["cached", "failed"])
        self.assertTrue(messages[0]["stale"])
        self.assertEqual(self.cache.path(self.source).read_bytes(), previous)

    def test_A06_primary_failure_fallback(self):
        for failure in (TimeoutError(), socket.gaierror(), ConnectionRefusedError(),
                        URLError("DNS"), *(HTTPError(data.INDEX_URLS[0], code, "fixture", {}, None)
                                           for code in (404, 429, 500)), ValueError("invalid")):
            with self.subTest(failure=type(failure).__name__):
                transport = Transport(failure, index_bytes())
                self.assertEqual(data.fetch(self.source, transport), index_bytes())
                self.assertEqual(len(transport.calls), 2)

    def test_A07_all_timeouts_finite_attempts(self):
        transport = Transport(TimeoutError(), TimeoutError())
        self.assertEqual(self.run_job(transport)[0]["state"], "failed")
        self.assertEqual(len(transport.calls), 2)

    def test_A08_malformed_cache_recovers(self):
        self.cache.write(self.source, index_bytes())
        path = self.cache.path(self.source)
        original = path.read_bytes()
        variants = [b"{", b"[]", b"null"]
        envelope = json.loads(original)
        for key, value in (("sha256", "bad"), ("schema", 99), ("source", {}),
                           ("content", "%%%"), ("refreshed", "bad")):
            variants.append(json.dumps(dict(envelope, **{key: value})).encode())
        for broken in variants:
            with self.subTest(broken=broken[:30]):
                path.write_bytes(broken)
                self.assertIsNone(self.cache.read(self.source))
                self.assertEqual(self.run_job(Transport(index_bytes()))[0]["state"], "updated")

    def test_A09_invalid_json_does_not_replace_cache(self):
        self.cache.write(self.source, index_bytes())
        original = self.cache.path(self.source).read_bytes()
        for content in (b"oops", b"[]", b'{"teams":{}}', b'{"teams":[{"codes":[{"timestamp":"nan"}]}]}'):
            messages = self.run_job(Transport(content, content), True)
            self.assertEqual(messages[-1]["state"], "failed")
            self.assertEqual(self.cache.path(self.source).read_bytes(), original)

    def test_A10_interrupted_atomic_replace(self):
        self.cache.write(self.source, index_bytes())
        previous = self.cache.path(self.source).read_bytes()
        with patch.object(data.os, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.cache.write(self.source, index_bytes())
        self.assertEqual(self.cache.path(self.source).read_bytes(), previous)
        self.assertEqual(list(self.cache.root.glob(".pending-*")), [])

    def test_A15_invalid_zip_and_traversal_rejected(self):
        source = data.source_identity("zip", ["https://raw.githubusercontent.com/test/team.zip"])
        data.validate_content(source, zip_bytes())
        for content in (b"not zip", zip_bytes("../Alpha.py"), zip_bytes("C:Alpha.py"), zip_bytes("\\Alpha.py")):
            with self.assertRaises((ValueError, zipfile.BadZipFile)):
                data.validate_content(source, content)

    def test_A16_A17_cache_operations_preserve_user_files(self):
        config = Path(self.temp.name) / "configs" / "custom_teams"
        config.mkdir(parents=True)
        original = {"team.json": b'{"code_mode":"import"}', "Alpha.py": b"# existing user code"}
        for name, content in original.items():
            (config / name).write_bytes(content)
        self.run_job(Transport(index_bytes()))
        self.run_job(Transport(TimeoutError(), TimeoutError()), True)
        self.assertEqual({p.name: p.read_bytes() for p in config.iterdir()}, original)

    def test_A20_non_ascii_snapshot_and_cache(self):
        root = Path(self.temp.name) / "離線鏡像"
        (root / "codes").mkdir(parents=True)
        (root / "teams").mkdir()
        payload = json.loads(index_bytes())
        payload["teams"] = payload["teams"][:1]
        (root / "teams.json").write_text(json.dumps(payload), encoding="utf-8")
        (root / "codes" / "test.zip").write_bytes(zip_bytes())
        (root / "teams" / "Alpha_Beta_Char0.json").write_text(json.dumps(payload["teams"][0]), encoding="utf-8")
        self.assertGreaterEqual(data.import_snapshot(root, self.cache), 3)
        self.assertIsNotNone(self.cache.read(self.source))
        team_source = data.source_identity("team", [url.replace("teams.json", "teams/Alpha_Beta_Char0.json")
                                                   for url in data.INDEX_URLS], ["Alpha", "Beta", "Char0"])
        self.assertIsNotNone(self.cache.read(team_source))

    def test_snapshot_decodes_unicode_without_accepting_encoded_traversal(self):
        root = Path(self.temp.name)
        (root / "codes").mkdir()
        archive = zip_bytes()
        (root / "codes" / "隊 A.zip").write_bytes(archive)
        prefix = "https://raw.githubusercontent.com/yamadafz/ok-ww-char-code/main/codes/"

        def snapshot(name):
            team = {"members": ["A", "B", "C"], "codes": [{"rawUrl": prefix + name}]}
            (root / "teams.json").write_text(json.dumps({"teams": [team]}))
            return data.import_snapshot(root, self.cache)

        name = "%E9%9A%8A%20A.zip"
        self.assertEqual(snapshot(name), 2)
        source = data.source_identity("zip", [prefix + name])
        self.assertEqual(self.cache.read(source)["content"], archive)
        for unsafe in ("%2e%2e/file.zip", "dir%2ffile.zip", "%5cfile.zip", "C%3afile.zip"):
            with self.assertRaisesRegex(ValueError, "Invalid snapshot"):
                snapshot(unsafe)

    def test_limits_allowlist_and_source_identity(self):
        for kind, urls in (("zip", ["http://raw.githubusercontent.com/a.zip"]),
                           ("zip", ["https://evil.invalid/a.zip"]),
                           ("zip", ["https://user:password@raw.githubusercontent.com/a.zip"]),
                           ("zip", ["https://raw.githubusercontent.com:444/a.zip"]),
                           ("team", [data.INDEX_URLS[0].replace("teams.json", "teams/../x.json")])):
            with self.assertRaises(ValueError):
                data.source_identity(kind, urls)
        with self.assertRaises(ValueError):
            data.validate_content(self.source, b" " * (5_000_000 + 1))
        team_source = data.source_identity("team", [data.INDEX_URLS[0].replace("teams.json", "teams/A_B_C.json")])
        zip_source = data.source_identity("zip", ["https://raw.githubusercontent.com/fixture/team.zip"])
        for source in (team_source, zip_source):
            with self.assertRaises(ValueError):
                data.validate_content(source, b" " * (data.LIMITS[source["kind"]] + 1))
        with self.assertRaises(ValueError):
            data.SafeRedirect("zip").redirect_request(None, None, 302, "", {}, "http://evil.invalid/a")
        self.cache.write(self.source, index_bytes())
        other = data.source_identity("index", list(reversed(data.INDEX_URLS)))
        self.assertIsNone(self.cache.read(other))
        root = self.cache.root.resolve()
        outside = Path(self.temp.name) / "outside.json"
        # Model a filesystem link resolving outside the declared cache root.
        with patch.object(Path, "resolve", side_effect=[root, outside]):
            with self.assertRaisesRegex(ValueError, "escapes"):
                self.cache.path(self.source)

    def test_team_members_checked_and_cache_damage_with_valid_digest(self):
        source = data.source_identity("team", [data.INDEX_URLS[0].replace("teams.json", "teams/Alpha_Beta_Gamma.json")],
                                      ["Alpha", "Beta", "Gamma"])
        with self.assertRaises(ValueError):
            data.validate_content(source, b'{"members":["Other"],"codes":[]}')
        self.cache.write(self.source, index_bytes())
        path = self.cache.path(self.source)
        envelope = json.loads(path.read_bytes())
        content = b'{"teams":false}'
        envelope.update(content=base64.b64encode(content).decode(), sha256=data.hashlib.sha256(content).hexdigest())
        path.write_text(json.dumps(envelope))
        self.assertIsNone(self.cache.read(self.source))


if __name__ == "__main__":
    unittest.main(verbosity=2)

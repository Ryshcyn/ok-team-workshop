"""Validated, persistent workshop data and isolated HTTP worker (stdlib only).

Cache digests detect damage; they do not authenticate community Python code.
This module never imports or executes downloaded code.
"""
import argparse
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import time
from urllib.parse import unquote, urlparse
from urllib.request import build_opener, HTTPRedirectHandler, Request
import zipfile

INDEX_URLS = (
    "https://raw.githubusercontent.com/yamadafz/ok-ww-char-code/main/teams.json",
    "https://raw.githubusercontent.com/derek3411888/ok-ww-char-code/main/teams.json",
)
ARCHIVE_HOSTS = {"cfokwwchar.ok-script.com", "raw.githubusercontent.com"}
LIMITS = {"index": 5_000_000, "team": 2_000_000, "zip": 20_000_000}
SCHEMA = 1
TTL = 24 * 60 * 60


def default_cache_dir():
    # No stable public host cache API exists; do not store data in plugin source.
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Caches"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "ok-team-workshop" / "cache-v1"


def validate_url(url, kind):
    parsed = urlparse(url)
    if (parsed.scheme != "https" or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Workshop download URL is invalid.")
    if kind == "zip":
        allowed = parsed.hostname in ARCHIVE_HOSTS
    else:
        allowed = any((kind == "index" and url == index) or (
            kind == "team" and url.startswith(index.removesuffix("teams.json") + "teams/")
            and re.fullmatch(r"[A-Za-z0-9_-]+\.json",
                             url.removeprefix(index.removesuffix("teams.json") + "teams/"))
        ) for index in INDEX_URLS)
    if not allowed:
        raise ValueError("Workshop download URL is invalid.")
    return url


def source_identity(kind, urls, members=None):
    if kind not in LIMITS or not urls or len(urls) > 2:
        raise ValueError("Invalid workshop source")
    for url in urls:
        validate_url(url, kind)
    return {"kind": kind, "urls": list(urls), "members": members}


def _codes(codes):
    if not isinstance(codes, list):
        raise ValueError("Workshop response is invalid.")
    for code in codes:
        if not isinstance(code, dict):
            raise ValueError("Workshop response is invalid.")
        for key in ("team", "name", "description", "author", "version", "filename", "rawUrl", "downloadUrl", "modifiedAt"):
            if key in code and not isinstance(code[key], str):
                raise ValueError("Workshop response is invalid.")
        if "members" in code:
            _members(code["members"])
        try:
            stamp = float(code.get("timestamp") or 0)
            if not math.isfinite(stamp):
                raise ValueError()
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Workshop response is invalid.") from error


def _members(members):
    if not isinstance(members, list) or any(not isinstance(m, str) or not m.strip() for m in members):
        raise ValueError("Workshop response is invalid.")


def validate_content(source, content):
    kind = source["kind"]
    if not content or len(content) > LIMITS[kind]:
        raise ValueError("Workshop response is too large or empty.")
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if (len(names) != 4 or len(set(names)) != 4 or "team.json" not in names
                    or any("\\" in name or ":" in name or PurePosixPath(name).name != name
                           or name in (".", "..") for name in names)
                    or any(info.is_dir() or info.file_size > 2_000_000 or info.flag_bits & 1
                           or (info.external_attr >> 16) & 0o170000 == 0o120000 for info in infos)):
                raise ValueError("Invalid Team Archive")
            manifest = json.loads(archive.read("team.json").decode("utf-8"))
            if not isinstance(manifest, dict) or any(
                not isinstance(manifest.get(key), str) or not manifest[key].strip()
                for key in ("name", "description", "author", "version", "team")
            ):
                raise ValueError("Invalid Team Archive")
            if any(not re.fullmatch(r"[A-Za-z_]\w*\.py", name) for name in names if name != "team.json"):
                raise ValueError("Invalid Team Archive")
            # Read every member to check CRC and UTF-8; never execute it.
            for name in names:
                archive.read(name).decode("utf-8")
        return manifest
    payload = json.loads(content.decode("utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("Workshop response is invalid.")
    if kind == "index":
        if not isinstance(payload.get("teams"), list):
            raise ValueError("Workshop response is invalid.")
        for team in payload["teams"]:
            if not isinstance(team, dict) or not isinstance(team.get("team", ""), str):
                raise ValueError("Workshop response is invalid.")
            _members(team.get("members", []))
            _codes(team.get("codes"))
    else:
        _codes(payload.get("codes"))
        if "members" in payload:
            _members(payload["members"])
            expected = source.get("members")
            if expected is not None and sorted(payload["members"], key=str.casefold) != sorted(expected, key=str.casefold):
                raise ValueError("Workshop returned a different team.")
    return payload


class Cache:
    def __init__(self, root=None, clock=time.time):
        self.root = Path(root) if root is not None else default_cache_dir()
        self.clock = clock

    def path(self, source):
        key = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
        root = self.root.resolve()
        path = root / (key + ".json")
        if path.resolve().parent != root:
            raise ValueError("Cache path escapes cache directory")
        return path

    def read(self, source):
        self.read_failed = True
        try:
            path = self.path(source)
            if path.stat().st_size > LIMITS[source["kind"]] * 2 + 10000:
                return None
            envelope = json.loads(path.read_text(encoding="utf-8"))
            if envelope["schema"] != SCHEMA or envelope["source"] != source:
                return None
            content = base64.b64decode(envelope["content"], validate=True)
            if hashlib.sha256(content).hexdigest() != envelope["sha256"]:
                return None
            validate_content(source, content)
            refreshed = envelope["refreshed"]
            if not isinstance(refreshed, (int, float)) or not math.isfinite(refreshed) or refreshed < 0:
                return None
            self.read_failed = False
            return {"content": content, "refreshed": refreshed,
                    "stale": self.clock() - refreshed >= TTL or refreshed > self.clock() + 300}
        except FileNotFoundError:
            self.read_failed = False
            return None
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, RecursionError):
            return None

    def write(self, source, content):
        validate_content(source, content)
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.path(source)
        refreshed = self.clock()
        envelope = {"schema": SCHEMA, "source": source, "refreshed": refreshed,
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "content": base64.b64encode(content).decode("ascii")}
        # One atomic envelope prevents metadata/data mismatch on interrupted writes.
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             prefix=".pending-", delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(envelope, handle, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return refreshed


class SafeRedirect(HTTPRedirectHandler):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl, self.kind)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class FetchFailure(ValueError):
    def __init__(self, categories):
        self.categories = sorted(set(categories))
        super().__init__("Workshop data source is unavailable. " + ", ".join(self.categories))


def fetch(source, opener=None):
    opener = opener or build_opener(SafeRedirect(source["kind"]))
    failures = []
    for url in source["urls"]:
        validate_url(url, source["kind"])
        try:
            with opener.open(Request(url, headers={"User-Agent": "ok-wuthering-waves"}), timeout=15) as response:
                validate_url(response.geturl(), source["kind"])
                content = response.read(LIMITS[source["kind"]] + 1)
            validate_content(source, content)
            return content
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
            # No private filesystem paths or credentials in the worker protocol.
            if isinstance(getattr(error, "reason", error), TimeoutError):
                failures.append("timeout")
            else:
                failures.append("network" if isinstance(error, OSError) else "invalid_data")
    raise FetchFailure(failures)


def run_request(request, emit, cache=None, opener=None):
    source = source_identity(request["kind"], request["urls"], request.get("members"))
    cache = cache or Cache()
    cached = cache.read(source)
    if cached:
        emit({"state": "cached", "refreshed": cached["refreshed"], "stale": cached["stale"],
              "content": base64.b64encode(cached["content"]).decode("ascii")})
        if not cached["stale"] and not request.get("refresh"):
            return
    try:
        content = fetch(source, opener)
        try:
            refreshed = cache.write(source, content)
            warning = False
        except OSError:
            refreshed, warning = time.time(), True
        emit({"state": "updated", "cache_read_failed": cache.read_failed, "refreshed": refreshed, "cache_write_failed": warning,
              "content": base64.b64encode(content).decode("ascii")})
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
        emit({"state": "failed", "has_cache": cached is not None, "cache_read_failed": cache.read_failed,
              "categories": getattr(error, "categories", ["invalid_data"]),
              "error": "Workshop request failed."})


def import_snapshot(snapshot, cache=None):
    """Import only allowlisted data referenced by teams.json; never run scripts."""
    root = Path(snapshot).resolve(strict=True)
    cache = cache or Cache()

    def read(relative, limit):
        path = (root / relative).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > limit:
            raise ValueError("Snapshot path escapes directory or exceeds size limit")
        return path.read_bytes()

    index = read("teams.json", LIMITS["index"])
    source = source_identity("index", INDEX_URLS)
    payload = validate_content(source, index)
    pending = [(source, Path("teams.json"))]
    seen = set()
    # A mirror uses the URL's repository-relative path; remote filenames are ignored.
    for team in payload["teams"]:
        members = team.get("members", [])
        slug = "_".join(sorted((re.sub(r"[^A-Za-z0-9-]+", "_", name).strip("_")
                                for name in members), key=str.casefold))
        relative = "teams/" + slug + ".json"
        if (root / relative).exists():
            urls = [url.replace("teams.json", relative) for url in INDEX_URLS]
            team_source = source_identity("team", urls, sorted(members, key=str.casefold))
            content = read(relative, LIMITS["team"])
            validate_content(team_source, content)
            pending.append((team_source, Path(relative)))
        for code in team["codes"]:
            url = code.get("rawUrl") or code.get("downloadUrl")
            if not url:
                continue
            parsed = urlparse(url)
            if parsed.hostname == "okwwcharcode.ok-script.com":
                url = parsed._replace(netloc="raw.githubusercontent.com").geturl()
                parsed = urlparse(url)
            archive_source = source_identity("zip", [url])
            if url in seen:
                continue
            seen.add(url)
            parts = PurePosixPath(parsed.path).parts
            if "codes" not in parts:
                continue
            # GitHub URLs percent-encode Unicode names on disk. Decode each
            # segment separately so escapes cannot introduce a new path.
            decoded = [unquote(part, errors="strict") for part in parts[parts.index("codes"):]]
            if any(part in (".", "..") or part.endswith((" ", "."))
                   or any(char in part for char in "/\\:\x00") for part in decoded):
                raise ValueError("Invalid snapshot archive path")
            relative = PurePosixPath(*decoded)
            if (root / relative).exists():
                content = read(relative, LIMITS["zip"])
                validate_content(archive_source, content)
                pending.append((archive_source, Path(relative)))
    # Validate the entire snapshot before changing any cache entry.
    for item_source, relative in pending:
        cache.write(item_source, read(relative, LIMITS[item_source["kind"]]))
    return len(pending)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--import-snapshot", type=Path)
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args()
    if args.import_snapshot:
        print(json.dumps({"imported": import_snapshot(args.import_snapshot, Cache(args.cache_dir))}))
        return
    request = json.loads(sys.stdin.buffer.readline(10000))

    def emit(message):
        print(json.dumps(message, separators=(",", ":")), flush=True)

    run_request(request, emit, Cache(args.cache_dir))


if __name__ == "__main__":
    main()

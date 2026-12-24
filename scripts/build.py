"""Build a reproducible OK-WW plugin archive using the Python standard library."""
import argparse
import ast
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "WorkshopTab.py", "WorkshopData.py", "WorkshopJobs.py", "TeamCodeCompat.py", "WorkshopExtras.py", "vendor/CustomCharLoader.py",
    "manifest.json", "README.md", "NOTICE.md", "LOCAL_PATCH.md", "LICENSE.txt", "CHANGELOG.md",
    "docs/OFFLINE-WORKSHOP.md",
)
IMAGES = ("docs/images/workshop-list.webp", "docs/images/team-code.webp")
COMPAT_MARKERS = ("# >>> ok-workshop compatibility", "# >>> ok-workshop extras")


def check_translations(page):
    """Reject a page whose UI strings are missing from any locale table.

    The plugin cannot rely on the host catalogue (ok-ww's ok.po only ships the
    host's own strings), so every string the page passes to ``tr()`` or
    ``translate_ui()`` must exist in each table of ``_locale_fallbacks``.
    """
    tree = ast.parse(page)
    tables = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "translate_ui":
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and any(
                        getattr(target, "id", None) == "_locale_fallbacks" for target in stmt.targets):
                    tables = ast.literal_eval(stmt.value)
    if not tables:
        raise ValueError("WorkshopTab.py lost its _locale_fallbacks tables")
    used = set()
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or not call.args:
            continue
        func = call.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in ("tr", "translate_ui"):
            continue
        value = call.args[0]
        # Dynamic keys (character names) cannot be checked here.
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            used.add(value.value)
    missing = {locale: sorted(used - set(entries)) for locale, entries in tables.items()}
    missing = {locale: values for locale, values in missing.items() if values}
    if missing:
        raise ValueError(f"Missing translations: {missing}")
    return len(used)


def build(tag=None, output_dir=None):
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8-sig"))
    version = manifest["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a stable X.Y.Z version")
    if tag and tag != "v" + version:
        raise ValueError(f"Tag {tag} does not match manifest version {version}")
    if manifest.get("custom_tabs") != [["WorkshopTab", "CharacterCodeTab"]] or manifest.get("tasks") != []:
        raise ValueError("Unexpected plugin entry points")
    ast.parse((ROOT / "WorkshopTab.py").read_text(encoding="utf-8"))
    page = (ROOT / "WorkshopTab.py").read_text(encoding="utf-8")
    if any(marker not in page for marker in COMPAT_MARKERS):
        raise ValueError("WorkshopTab.py lost the ok-workshop compatibility sections")
    check_translations(page)
    missing = [name for name in FILES + IMAGES if not (ROOT / name).is_file()]
    if missing:
        raise ValueError(f"Missing plugin files: {missing}")
    out = Path(output_dir) if output_dir else ROOT / "dist"
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f"ok-team-workshop-{version}.zip"
    if archive.exists() or archive.with_suffix('.zip.sha256').exists():
        raise FileExistsError(f"Build output already exists: {archive}")
    # Wrap the tree in the folder ok-ww expects: scan_import_folders() requires
    # ok_import/<manifest file_name>/, and extracting the zip by its own name
    # would otherwise produce that hyphenated name. The host importer and the
    # in-plugin updater both accept one enclosing folder.
    folder = manifest["file_name"]
    with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=9) as zf:
        for name in FILES + IMAGES:
            if name.endswith(".webp"):
                data = (ROOT / name).read_bytes()
            else:
                data = (ROOT / name).read_text(encoding="utf-8-sig").replace("\r\n", "\n").encode("utf-8")
            info = ZipInfo(f"{folder}/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, data)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    print(archive)
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Optional release tag, e.g. v1.0.0")
    parser.add_argument("--output-dir", type=Path, help="Fresh output directory (default: dist)")
    args = parser.parse_args()
    build(args.tag, args.output_dir)

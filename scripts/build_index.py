#!/usr/bin/env python3
"""Build and validate EchoShelf Mihon-style audio source index files."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"
INDEX_PATH = ROOT / "index.json"
INDEX_MIN_PATH = ROOT / "index.min.json"

REQUIRED_FIELDS = ("id", "name", "version", "lang", "type", "description")
VALID_TYPES = {"api_json", "rss", "opds", "webdav"}
VALID_AUTH_MODES = {"none", "header", "cookie", "basic", "web_login"}
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def validate_manifest(data: Any, dir_name: str, file_path: Path) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(f"{file_path}: manifest must be a JSON object")

    for field in REQUIRED_FIELDS:
        val = data.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{file_path}: missing or empty required field '{field}'")

    source_id = data["id"]
    if not ID_PATTERN.match(source_id):
        raise ValueError(f"{file_path}: invalid id '{source_id}' (must match ^[a-z0-9][a-z0-9-]*$)")
    if source_id != dir_name:
        raise ValueError(f"{file_path}: id '{source_id}' must match directory name '{dir_name}'")

    source_type = data["type"]
    if source_type not in VALID_TYPES:
        raise ValueError(f"{file_path}: invalid type '{source_type}', expected one of {sorted(VALID_TYPES)}")

    auth = data.get("auth")
    if auth is not None:
        if not isinstance(auth, dict):
            raise ValueError(f"{file_path}: 'auth' must be an object")
        mode = auth.get("mode", "none")
        if mode not in VALID_AUTH_MODES:
            raise ValueError(f"{file_path}: invalid auth.mode '{mode}'")
        fields = auth.get("fields", [])
        if not isinstance(fields, list):
            raise ValueError(f"{file_path}: 'auth.fields' must be a list")
        for idx, item in enumerate(fields):
            if not isinstance(item, dict) or not item.get("key") or not item.get("label"):
                raise ValueError(f"{file_path}: auth.fields[{idx}] must contain 'key' and 'label'")

    return data


def build_payload() -> dict[str, Any]:
    if not SOURCES_DIR.is_dir():
        raise FileNotFoundError(f"Missing sources directory: {SOURCES_DIR}")

    manifests: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for entry in sorted(SOURCES_DIR.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        manifest_path = entry / "manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Missing manifest.json in {entry}")
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = validate_manifest(raw, entry.name, manifest_path)
        if manifest["id"] in seen_ids:
            raise ValueError(f"Duplicate source id: {manifest['id']}")
        seen_ids.add(manifest["id"])
        manifests.append(manifest)

    return {
        "schemaVersion": 1,
        "repoName": "EchoShelf Official Sources",
        "repoUrl": "https://github.com/MIKUKANO/echo-shelf-sources",
        "sources": manifests,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or check EchoShelf source index.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate manifests and verify index.json / index.min.json are up to date.",
    )
    args = parser.parse_args()

    payload = build_payload()
    pretty_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    min_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"

    if args.check:
        errors: list[str] = []
        if not INDEX_PATH.is_file() or INDEX_PATH.read_text(encoding="utf-8") != pretty_text:
            errors.append("index.json is missing or out of sync; run python3 scripts/build_index.py")
        if not INDEX_MIN_PATH.is_file() or INDEX_MIN_PATH.read_text(encoding="utf-8") != min_text:
            errors.append("index.min.json is missing or out of sync; run python3 scripts/build_index.py")
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(f"OK: validated {len(payload['sources'])} source(s) and verified index files.")
        return 0

    INDEX_PATH.write_text(pretty_text, encoding="utf-8", newline="\n")
    INDEX_MIN_PATH.write_text(min_text, encoding="utf-8", newline="\n")
    print(f"Generated index.json and index.min.json with {len(payload['sources'])} source(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

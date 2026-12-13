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
VALID_RULE_ACTIONS = ("latest", "search", "detail", "chapters", "stream", "collection", "recent")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _validate_str_map(value: Any, field_name: str, file_path: Path) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{file_path}: '{field_name}' must be an object")
    for k, v in value.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ValueError(f"{file_path}: '{field_name}' entries must be string-to-string pairs")


def _validate_positive_int(value: Any, field_name: str, file_path: Path) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{file_path}: '{field_name}' must be a positive integer")


def _validate_str_list(value: Any, field_name: str, file_path: Path) -> None:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError(f"{file_path}: '{field_name}' must be a list of strings")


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
        expired_statuses = auth.get("expiredStatuses")
        if expired_statuses is not None:
            if not isinstance(expired_statuses, list):
                raise ValueError(f"{file_path}: 'auth.expiredStatuses' must be a list")
            for idx, code in enumerate(expired_statuses):
                if isinstance(code, bool) or not isinstance(code, (int, str)):
                    raise ValueError(
                        f"{file_path}: auth.expiredStatuses[{idx}] must be an integer or string"
                    )
        if "methods" in auth and auth["methods"] is not None:
            _validate_str_list(auth["methods"], "auth.methods", file_path)
        if "userInfoFields" in auth and auth["userInfoFields"] is not None:
            _validate_str_map(auth["userInfoFields"], "auth.userInfoFields", file_path)
        web_view = auth.get("webView")
        if web_view is not None:
            if not isinstance(web_view, dict):
                raise ValueError(f"{file_path}: 'auth.webView' must be an object")
            for list_key in (
                "allowExternalSchemes",
                "cookieDomains",
                "successUrlPatterns",
                "interceptRedirectHosts",
            ):
                if list_key in web_view and web_view[list_key] is not None:
                    _validate_str_list(web_view[list_key], f"auth.webView.{list_key}", file_path)

    headers = data.get("headers")
    if headers is not None:
        _validate_str_map(headers, "headers", file_path)

    endpoints = data.get("endpoints")
    if endpoints is not None:
        _validate_str_map(endpoints, "endpoints", file_path)

    playback = data.get("playback")
    if playback is not None:
        if not isinstance(playback, dict):
            raise ValueError(f"{file_path}: 'playback' must be an object")
        if "streamHeaders" in playback and playback["streamHeaders"] is not None:
            _validate_str_map(playback["streamHeaders"], "playback.streamHeaders", file_path)
        for key in ("maxConcurrency", "streamTtlSeconds"):
            if key in playback and playback[key] is not None:
                _validate_positive_int(playback[key], f"playback.{key}", file_path)
        if "fallbackHosts" in playback and playback["fallbackHosts"] is not None:
            _validate_str_list(playback["fallbackHosts"], "playback.fallbackHosts", file_path)
        qualities = playback.get("qualities")
        quality_ids: set[str] = set()
        if qualities is not None:
            if not isinstance(qualities, list):
                raise ValueError(f"{file_path}: 'playback.qualities' must be a list")
            for idx, q in enumerate(qualities):
                if not isinstance(q, dict):
                    raise ValueError(f"{file_path}: playback.qualities[{idx}] must be an object")
                for req_k in ("id", "label", "paramValue", "format"):
                    q_val = q.get(req_k)
                    if not isinstance(q_val, str) or not q_val.strip():
                        raise ValueError(
                            f"{file_path}: playback.qualities[{idx}].{req_k} must be a non-empty string"
                        )
                quality_ids.add(q["id"])
                if "bitrateKbps" in q and q["bitrateKbps"] is not None:
                    _validate_positive_int(
                        q["bitrateKbps"], f"playback.qualities[{idx}].bitrateKbps", file_path
                    )
                for bool_key in ("requiresVip", "requiresDecryption", "default"):
                    if bool_key in q and not isinstance(q[bool_key], bool):
                        raise ValueError(
                            f"{file_path}: playback.qualities[{idx}].{bool_key} must be a boolean"
                        )
        default_quality = playback.get("defaultQuality")
        if default_quality is not None:
            if not isinstance(default_quality, str) or not default_quality.strip():
                raise ValueError(f"{file_path}: 'playback.defaultQuality' must be a non-empty string")
            if qualities is not None and default_quality not in quality_ids:
                raise ValueError(
                    f"{file_path}: playback.defaultQuality '{default_quality}' not found in playback.qualities"
                )
        decryption = playback.get("decryption")
        if decryption is not None:
            if not isinstance(decryption, dict):
                raise ValueError(f"{file_path}: 'playback.decryption' must be an object")
            if "enabled" in decryption and not isinstance(decryption["enabled"], bool):
                raise ValueError(f"{file_path}: 'playback.decryption.enabled' must be a boolean")
            for key in ("ekeyField", "outputFormat"):
                if key in decryption:
                    value = decryption[key]
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(
                            f"{file_path}: 'playback.decryption.{key}' must be a non-empty string"
                        )
            if "encryptedExtensions" in decryption:
                _validate_str_list(
                    decryption["encryptedExtensions"],
                    "playback.decryption.encryptedExtensions",
                    file_path,
                )

    rules = data.get("rules")
    if rules is not None:
        if not isinstance(rules, dict):
            raise ValueError(f"{file_path}: 'rules' must be an object")
        for action_name in VALID_RULE_ACTIONS:
            action = rules.get(action_name)
            if action is None:
                continue
            if not isinstance(action, dict):
                raise ValueError(f"{file_path}: 'rules.{action_name}' must be an object")
            path_val = action.get("path")
            if not isinstance(path_val, str) or not path_val.strip():
                raise ValueError(f"{file_path}: 'rules.{action_name}.path' must be a non-empty string")
            if "fields" in action and action["fields"] is not None:
                _validate_str_map(action["fields"], f"rules.{action_name}.fields", file_path)
            if "rejectIfNonEmpty" in action and action["rejectIfNonEmpty"] is not None:
                rejects = action["rejectIfNonEmpty"]
                if not isinstance(rejects, list) or not all(isinstance(x, str) for x in rejects):
                    raise ValueError(
                        f"{file_path}: 'rules.{action_name}.rejectIfNonEmpty' must be a list of strings"
                    )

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
        "repoName": "EchoShelf 官方音源仓库",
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

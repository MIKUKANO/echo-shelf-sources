#!/usr/bin/env python3
"""Build and validate EchoShelf Mihon-style audio source index files."""

from __future__ import annotations

import argparse
import json
import re
import os
import tempfile
from urllib.parse import urlsplit
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"
INDEX_PATH = ROOT / "index.json"
INDEX_MIN_PATH = ROOT / "index.min.json"

REQUIRED_FIELDS = ("id", "name", "version", "lang", "type", "description")
VALID_TYPES = {"api_json", "rss"}
VALID_AUTH_MODES = {"none", "header", "cookie", "basic", "web_login", "native", "native_only"}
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


def _validate_action(action: Any, where: str, allowed: set[str]) -> None:
    if not isinstance(action, dict):
        raise ValueError(f"{where}: expected an action object")
    path = action.get("path", "")
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or "\\" in path:
        raise ValueError(f"{where}.path: expected a relative path starting with a single /")
    rest = re.sub(r"\{([A-Za-z]+)\}", lambda match: "" if match[1] in allowed else match[0], path)
    if "{" in rest or "}" in rest:
        raise ValueError(f"{where}.path: unsupported placeholder, allowed {sorted(allowed)}")
    if action.get("method", "GET") not in ("GET", "POST"):
        raise ValueError(f"{where}.method: expected GET or POST")
    if not isinstance(action.get("requiresAuth", False), bool):
        raise ValueError(f"{where}.requiresAuth: expected boolean")
    for key in ("pageSize", "maxPageSize"):
        if key in action:
            _validate_positive_int(action[key], key, Path(where))
    for key in ("itemsPath", "dataPath", "totalPath"):
        if key in action and not isinstance(action[key], str):
            raise ValueError(f"{where}.{key}: expected string")
    _validate_str_map(action.get("fields", {}), "fields", Path(where))
    _validate_str_list(action.get("rejectIfNonEmpty", []), "rejectIfNonEmpty", Path(where))


def _validate_feeds(rules: dict, group: str, file_path: Path) -> None:
    feeds = rules.get(group, [])
    if not isinstance(feeds, list):
        raise ValueError(f"{file_path}: rules.{group} must be an array")
    chart = group == "rankings"
    seen = set()
    for i, feed in enumerate(feeds):
        where = f"{file_path}: rules.{group}[{i}]"
        if not isinstance(feed, dict):
            raise ValueError(f"{where}: expected object")
        allowed = {"id", "title", "action"} | ({"periods", "defaultPeriod"} if chart else {"query"})
        if set(feed) - allowed:
            raise ValueError(f"{where}: unknown keys {sorted(set(feed) - allowed)}")
        for key in ("id", "title"):
            value = feed.get(key)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"{where}.{key}: expected nonempty trimmed string")
        if feed["id"] in seen:
            raise ValueError(f"{where}: duplicate id {feed['id']}")
        seen.add(feed["id"])
        if "query" in feed:
            if ("action" in feed or not rules.get("search") or
                    not isinstance(feed["query"], str) or not feed["query"].strip()):
                raise ValueError(f"{where}: query needs rules.search and excludes action")
            continue
        action = feed.get("action")
        _validate_action(action, where + ".action", {"id", "page", "offset", "pageSize", "period"})
        if not action.get("itemsPath", "").strip():
            raise ValueError(f"{where}.action.itemsPath: missing book list")
        if "{period}" in action["path"]:
            periods = feed.get("periods")
            if not chart or not isinstance(periods, dict) or not periods:
                raise ValueError(f"{where}: expected chart periods")
            _validate_str_map(periods, "periods", Path(where))
            if any(not key.strip() or not label.strip() for key, label in periods.items()):
                raise ValueError(f"{where}: empty period key or label")
            if "defaultPeriod" in feed and (not isinstance(feed["defaultPeriod"], str)
                                           or feed["defaultPeriod"] not in periods):
                raise ValueError(f"{where}: invalid defaultPeriod")
        elif "periods" in feed or "defaultPeriod" in feed:
            raise ValueError(f"{where}: period parameters need {{period}} in the action path")


def _validate_rules(rules: Any, file_path: Path) -> None:
    if not isinstance(rules, dict):
        raise ValueError(f"{file_path}: api_json requires rules")
    if not isinstance(rules.get("showLatest", True), bool):
        raise ValueError(f"{file_path}: rules.showLatest must be boolean")
    if not any(rules.get(key) for key in ("latest", "search", "categories", "rankings")):
        raise ValueError(f"{file_path}: missing discovery rules")
    paging = {"page", "pageSize", "offset"}
    for name, allowed in {
        "latest": paging, "search": paging | {"query"}, "detail": {"bookId"},
        "chapters": paging | {"bookId"}, "stream": {"bookId", "chapterId", "section", "quality"},
        "collection": set(), "recent": set(),
    }.items():
        if name in rules:
            _validate_action(rules[name], f"{file_path}: rules.{name}", allowed)
            if name in ("latest", "search", "chapters") and not rules[name].get("itemsPath", "").strip():
                raise ValueError(f"{file_path}: rules.{name}.itemsPath is required")
    for group in ("categories", "rankings"):
        _validate_feeds(rules, group, file_path)
    if "progressSync" in rules:
        _validate_progress_sync(rules, file_path)


def _validate_progress_sync(rules: dict, file_path: Path) -> None:
    where = f"{file_path}: rules.progressSync"
    recent = rules.get("recent", {})
    if (recent.get("requiresAuth") is not True or recent.get("method", "GET") != "GET"
            or not recent.get("itemsPath")
            or not all(recent.get("fields", {}).get(k) for k in ("id", "lastSection", "lastPositionSec"))):
        raise ValueError(f"{where}: needs authenticated recent records")
    sync = rules["progressSync"]
    if (not isinstance(sync, dict) or set(sync) != {"path", "listField", "match", "fields"}
            or not isinstance(sync["path"], str)
            or not re.fullmatch(r"/(?!/)[A-Za-z0-9_/-]+", sync["path"])):
        raise ValueError(f"{where}: invalid progress endpoint")
    fields, match = sync["fields"], sync["match"]
    _validate_str_map(fields, "progressSync.fields", file_path)
    required = {"bookId", "chapterId", "section", "page", "title", "positionSec", "updatedAt", "listenedSec"}
    if (set(fields) != required or len(set(fields.values())) != len(required)
            or not isinstance(match, dict) or set(fields.values()).intersection(match)
            or any(type(v) is not int for v in match.values())
            or not all(isinstance(k, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", k)
                       for k in [*match, *fields.values(), sync["listField"]])):
        raise ValueError(f"{where}: invalid field names, constants or overlaps")


def _validate_native_login(auth: dict, base, file_path: Path) -> None:
    config = auth["nativeLogin"]
    where = f"{file_path}: auth.nativeLogin"
    if (auth.get("mode") not in {"web_login", "native", "native_only"} or not auth.get("checkEndpoint")
            or not (auth.get("userInfoFields") or {}).get("userId")
            or auth.get("cookieHeader", "Cookie") != "Cookie"):
        raise ValueError(f"{where}: expected verified native cookie session")
    allowed = {
        "format", "path", "captchaAppId", "fields", "privacyUrl", "termsUrl",
        "baseUrl", "method", "passwordEncoding", "extraFields",
        "sessionPath", "sessionCookieName", "phoneCode",
    }
    if (not isinstance(config, dict)
            or set(config) - allowed
            or config.get("format", "base64_json") not in {"base64_json", "json", "form", "md5_form"}
            or not isinstance(config["path"], str)
            or not re.fullmatch(r"/(?!/)[A-Za-z0-9_/-]+", config["path"])
            or config.get("method", "POST") != "POST"
            or config.get("passwordEncoding", "md5" if config.get("format") == "md5_form" else "base64")
            not in {"plain", "base64", "md5"}
            or not isinstance(config.get("captchaAppId", ""), str)
            or (config.get("captchaAppId", "") != ""
                and not re.fullmatch(r"[0-9]{6,15}", config["captchaAppId"]))):
        raise ValueError(f"{where}: invalid native login configuration")
    auth_base = urlsplit(config.get("baseUrl", "") or f"{base.scheme}://{base.netloc}")
    if auth_base.scheme != "https" or not auth_base.hostname or auth_base.username is not None \
            or auth_base.query or auth_base.fragment:
        raise ValueError(f"{where}: baseUrl must be HTTPS without user info, query or fragment")
    fields = config["fields"]
    _validate_str_map(fields, "auth.nativeLogin.fields", file_path)
    if (set(fields) != {"account", "password", "ticket", "random"}
            or len(set(fields.values())) != 4
            or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value) for value in fields.values())):
        raise ValueError(f"{where}: invalid field names")
    extra = config.get("extraFields", {})
    _validate_str_map(extra, "auth.nativeLogin.extraFields", file_path)
    if any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key) or len(value) > 256
           for key, value in extra.items()):
        raise ValueError(f"{where}: invalid extra field names")
    phone = config.get("phoneCode")
    if phone is not None:
        phone_allowed = {
            "requestPath", "requestBaseUrl", "baseUrl", "requestMethod", "requestFields",
            "requestExtraFields", "path", "method", "format", "captchaAppId",
            "fields", "extraFields", "sessionPath", "sessionCookieName",
        }
        if not isinstance(phone, dict) or set(phone) - phone_allowed:
            raise ValueError(f"{where}.phoneCode: invalid fields")
        for key in ("requestPath", "path"):
            if not isinstance(phone.get(key), str) or not re.fullmatch(
                    r"/(?!/)[A-Za-z0-9_./-]+", phone[key]) or "//" in phone[key] \
                    or {".", ".."}.intersection(phone[key].split("/")):
                raise ValueError(f"{where}.phoneCode: invalid path")
        if phone.get("requestMethod", "GET") not in {"GET", "POST"} \
                or phone.get("method", "POST") != "POST" \
                or phone.get("format", "form") not in {"form", "json"}:
            raise ValueError(f"{where}.phoneCode: invalid method or format")
        if "captchaAppId" in phone and (not isinstance(phone["captchaAppId"], str)
                or not re.fullmatch(r"[0-9]{6,15}", phone["captchaAppId"])):
            raise ValueError(f"{where}.phoneCode: invalid captcha id")
        for name in ("requestBaseUrl", "baseUrl"):
            if name not in phone:
                continue
            raw = phone[name]
            if not isinstance(raw, str):
                raise ValueError(f"{where}.phoneCode: invalid {name}")
            base_url = urlsplit(raw)
            if (base_url.scheme != "https" or not base_url.hostname
                    or base_url.username is not None or "?" in raw or "#" in raw):
                raise ValueError(f"{where}.phoneCode: invalid {name}")
        if (not isinstance(phone.get("sessionPath", ""), str)
                or len(phone.get("sessionPath", "")) > 256
                or not isinstance(phone.get("sessionCookieName", "token"), str)
                or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", phone.get("sessionCookieName", "token"))):
            raise ValueError(f"{where}.phoneCode: invalid session fields")
        for key, required in (("requestFields", {"phone", "ticket", "random", "loginKey"}),
                              ("fields", {"phone", "code", "loginKey"})):
            values = phone.get(key)
            if not isinstance(values, dict) or set(values) != required:
                raise ValueError(f"{where}.phoneCode: invalid {key}")
            _validate_str_map(values, f"auth.nativeLogin.phoneCode.{key}", file_path)
            if len(set(values.values())) != len(values) or any(
                    not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value)
                    for value in values.values()):
                raise ValueError(f"{where}.phoneCode: invalid {key} names")
        for key, mapping in (("requestExtraFields", "requestFields"), ("extraFields", "fields")):
            values = phone.get(key, {})
            _validate_str_map(values, f"auth.nativeLogin.phoneCode.{key}", file_path)
            if set(values).intersection(phone[mapping].values()) or any(
                    not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or len(value) > 256
                   for name, value in values.items()):
                raise ValueError(f"{where}.phoneCode: invalid {key}")
    session_path = config.get("sessionPath", "")
    session_cookie = config.get("sessionCookieName", "token")
    if (not isinstance(session_path, str) or len(session_path) > 256
            or (session_path and not re.fullmatch(
                r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*(?:\|[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*)*",
                session_path))
            or not isinstance(session_cookie, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", session_cookie or "token")):
        raise ValueError(f"{where}: invalid session extraction fields")
    for key in ("termsUrl", "privacyUrl"):
        value = config.get(key, "")
        url = urlsplit(value if isinstance(value, str) else "")
        if value and (url.scheme, url.netloc) not in {
            (base.scheme, base.netloc), (auth_base.scheme, auth_base.netloc)
        }:
            raise ValueError(f"{where}: {key} must share the API origin")


def validate_manifest(data: Any, dir_name: str, file_path: Path) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(f"{file_path}: manifest must be a JSON object")

    for field in REQUIRED_FIELDS:
        val = data.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{file_path}: missing or empty required field '{field}'")

    source_id = data["id"]
    if source_id == "local-audio" or not ID_PATTERN.fullmatch(source_id):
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
                if q["id"] in quality_ids:
                    raise ValueError(f"{file_path}: duplicate quality id")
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

    if playback and not isinstance(playback.get("strictAudio", False), bool):
        raise ValueError(f"{file_path}: playback.strictAudio must be boolean")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", data["version"]):
        raise ValueError(f"{file_path}: use a numeric major.minor.patch version")
    if source_type == "api_json":
        base = urlsplit(data.get("baseUrl", ""))
        if base.scheme != "https" or not base.hostname or base.username is not None or base.query or base.fragment:
            raise ValueError(f"{file_path}: expected HTTPS baseUrl without user info, query or fragment")
        _validate_rules(data.get("rules"), file_path)
        rules = data["rules"]
        if "nativeLogin" in (auth or {}) or "progressSync" in rules:
            if (not isinstance(rules.get("statusField"), str) or not rules["statusField"].strip()
                    or not isinstance(rules.get("successValues"), list) or not rules["successValues"]
                    or any(type(code) not in (int, str) or not str(code).strip()
                           for code in rules["successValues"])):
                raise ValueError(f"{file_path}: account requests require explicit success statuses")
        if auth and "nativeLogin" in auth:
            _validate_native_login(auth, base, file_path)
        if auth and auth.get("mode") == "web_login":
            login = urlsplit(auth.get("loginUrl", ""))
            if (login.scheme, login.netloc) != (base.scheme, base.netloc):
                raise ValueError(f"{file_path}: loginUrl must share the API origin")
        for key in ("checkEndpoint", "logoutEndpoint"):
            if auth and auth.get(key):
                _validate_action({"path": auth[key]}, f"{file_path}: auth.{key}", set())
    elif not any(field["key"] == "feedUrl" for field in (auth or {}).get("fields", [])):
        raise ValueError(f"{file_path}: rss requires a feedUrl field")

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
        "repoName": "听屿社区音源",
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

    for path, text in [(INDEX_PATH, pretty_text), (INDEX_MIN_PATH, min_text)]:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", newline="\n", delete=False) as f:
            f.write(text)
        os.replace(f.name, path)
    print(f"Generated index.json and index.min.json with {len(payload['sources'])} source(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
